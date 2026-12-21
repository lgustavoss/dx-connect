"""Geração / cancelamento de boleto a partir do título (#365)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.models.atendente import Atendente
from app.models.comercial_contrato import Contrato
from app.models.empresa import Empresa
from app.models.faturamento import (
    ANEXO_BOLETO,
    FATURA_APROVADA,
    PROVEDOR_BOLETO_CLOUD,
    Fatura,
    TituloReceber,
    TITULO_CANCELADO,
    TITULO_PAGO,
)
from app.models.boleto_pool import CobrancaContaBancaria
from app.services import faturamento as fat_svc
from app.services.cobranca.boleto_cloud import BoletoCloudErro
from app.services.cobranca.faturamento_cobranca import resolver_credenciais
from app.services.cobranca.provedor import PagadorBoleto, PedidoBoleto, get_provedor
from app.services.secret_box import decrypt_str

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResultadoGeracaoBoleto:
    """Resultado tipado: a rota decide commit + HTTP (#365)."""

    titulo: TituloReceber
    ok: bool
    detalhe: str | None = None
    status_code: int = 200


def _token_controle(titulo_id: int) -> str:
    return f"desk-titulo-{titulo_id}"


def _so_digitos(valor: str | None) -> str:
    return re.sub(r"\D+", "", valor or "")


def _juros_diario_de_mensal(percentual_mes) -> Decimal | None:
    """API do provedor espera juros % ao dia; a política guarda % ao mês."""
    if percentual_mes is None:
        return None
    mes = Decimal(str(percentual_mes))
    if mes < 0:
        return None
    return (mes / Decimal("30")).quantize(Decimal("0.0001"))


def _instrucao_encargos(
    *,
    multa,
    juros_mes,
    desconto,
    desconto_dias,
    competencia: str,
) -> str:
    partes = [f"Ref. {competencia}."]
    if multa is not None:
        partes.append(f"Após o vencimento: multa de {Decimal(str(multa)):.2f}%.")
    if juros_mes is not None:
        partes.append(f"Juros de {Decimal(str(juros_mes)):.2f}% ao mês.")
    if desconto is not None:
        dias = 0 if desconto_dias is None else int(desconto_dias)
        if dias <= 0:
            partes.append(f"Desconto de {Decimal(str(desconto)):.2f}% até o vencimento.")
        else:
            partes.append(
                f"Desconto de {Decimal(str(desconto)):.2f}% se pago até {dias} dia(s) antes do vencimento."
            )
    if len(partes) == 1:
        partes.append("Não receber após o vencimento.")
    return " ".join(partes)[:500]


def _token_conta_legado(db: Session) -> str | None:
    """Fallback transitório: token ainda gravado na conta bancária local."""
    row = (
        db.query(CobrancaContaBancaria)
        .filter(CobrancaContaBancaria.ativo.is_(True))
        .order_by(CobrancaContaBancaria.padrao.desc(), CobrancaContaBancaria.id.asc())
        .first()
    )
    if not row or not (row.boleto_cloud_token_cifrado or "").strip():
        return None
    try:
        return decrypt_str(row.boleto_cloud_token_cifrado)
    except ValueError as e:
        raise HTTPException(status_code=500, detail="Token de emissão legado ilegível.") from e


def _resolver_conta_token(db: Session, cred_token: str | None) -> str:
    token = (cred_token or "").strip() or _token_conta_legado(db)
    if not token:
        raise HTTPException(
            status_code=400,
            detail=(
                "Token de emissão não configurado. Peça ao administrador para "
                "cadastrar o token no pool de cobrança do painel Ops."
            ),
        )
    return token


def _pagador_do_titulo(db: Session, titulo: TituloReceber) -> PagadorBoleto:
    empresa: Empresa | None = titulo.empresa
    if empresa is None and titulo.empresa_id:
        empresa = db.query(Empresa).filter(Empresa.id == titulo.empresa_id).first()
    contrato = titulo.contrato or db.query(Contrato).filter(Contrato.id == titulo.contrato_id).first()
    linha = fat_svc._linha_contrato(db, contrato) if contrato else None

    nome = (
        (linha.razao_social if linha else None)
        or (empresa.razao_social if empresa else None)
        or (empresa.nome if empresa else None)
        or "Pagador"
    )
    doc = (linha.cnpj if linha else None) or (empresa.cnpj_cpf if empresa else None) or ""
    if len(_so_digitos(doc)) < 11:
        raise HTTPException(
            status_code=400,
            detail="Empresa/contrato sem CNPJ/CPF do pagador — complete o cadastro fiscal.",
        )
    return PagadorBoleto(
        nome=nome.strip()[:200],
        documento=doc,
        cep=empresa.cep if empresa else None,
        uf=empresa.estado if empresa else None,
        cidade=empresa.cidade if empresa else None,
        bairro=empresa.bairro if empresa else None,
        endereco=empresa.endereco if empresa else None,
        numero=empresa.numero if empresa else None,
        complemento=empresa.complemento if empresa else None,
    )


def _titulo_carregado(db: Session, titulo_id: int) -> TituloReceber:
    row = (
        db.query(TituloReceber)
        .options(
            joinedload(TituloReceber.fatura).joinedload(Fatura.anexos),
            joinedload(TituloReceber.empresa),
            joinedload(TituloReceber.contrato),
        )
        .filter(TituloReceber.id == titulo_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Título não encontrado.")
    return row


def gerar_boleto_titulo(
    db: Session,
    titulo_id: int,
    *,
    ator: Atendente,
    provedor_override=None,
) -> ResultadoGeracaoBoleto:
    titulo = _titulo_carregado(db, titulo_id)
    if titulo.status in (TITULO_PAGO, TITULO_CANCELADO):
        raise HTTPException(status_code=400, detail="Não é possível gerar boleto para título pago ou cancelado.")

    # Idempotência: já emitido e ativo.
    if (titulo.boleto_token or "").strip() and (titulo.boleto_status or "").lower() not in (
        "cancelado",
        "baixado",
        "erro",
    ):
        return ResultadoGeracaoBoleto(titulo=titulo, ok=True)

    fatura = titulo.fatura
    if fatura is not None and fatura.status != FATURA_APROVADA:
        raise HTTPException(status_code=400, detail="A fatura precisa estar aprovada para gerar o boleto.")

    cred = resolver_credenciais(db)
    conta_token = _resolver_conta_token(db, cred.conta_token)
    pagador = _pagador_do_titulo(db, titulo)
    pol = fat_svc.garantir_politica(db)
    multa = pol.boleto_multa_percentual
    juros_mes = pol.boleto_juros_mes_percentual
    desconto = pol.boleto_desconto_percentual
    desconto_dias = pol.boleto_desconto_dias_antes

    pedido = PedidoBoleto(
        token_controle=_token_controle(titulo.id),
        valor=Decimal(str(titulo.valor)),
        vencimento=titulo.vencimento,
        emissao=fat_svc._hoje(),
        titulo=f"{titulo.tipo or 'cobranca'} {titulo.competencia}".strip(),
        numero_documento=str(titulo.id),
        pagador=pagador,
        conta_token=conta_token,
        instrucao=_instrucao_encargos(
            multa=multa,
            juros_mes=juros_mes,
            desconto=desconto,
            desconto_dias=desconto_dias,
            competencia=titulo.competencia,
        ),
        multa_percentual=Decimal(str(multa)) if multa is not None else None,
        juros_diario_percentual=_juros_diario_de_mensal(juros_mes),
        desconto_percentual=Decimal(str(desconto)) if desconto is not None else None,
        desconto_dias_antes=int(desconto_dias) if desconto_dias is not None else None,
    )

    provedor = provedor_override or get_provedor(api_key=cred.api_key, api_base_url=cred.api_base_url)
    try:
        emitido = provedor.emitir(pedido)
    except BoletoCloudErro as e:
        titulo.boleto_ultimo_erro = e.mensagem[:2000]
        titulo.boleto_status = "erro"
        db.flush()
        return ResultadoGeracaoBoleto(
            titulo=titulo,
            ok=False,
            detalhe=e.mensagem,
            status_code=502,
        )
    except Exception as e:
        detalhe = "Falha inesperada ao gerar o boleto."
        titulo.boleto_ultimo_erro = f"Erro inesperado na emissão: {type(e).__name__}"
        titulo.boleto_status = "erro"
        db.flush()
        logger.exception("boleto_emissao_falhou titulo=%s", titulo.id)
        return ResultadoGeracaoBoleto(
            titulo=titulo,
            ok=False,
            detalhe=detalhe,
            status_code=502,
        )

    titulo.boleto_token = emitido.token
    titulo.boleto_provedor = cred.provedor or PROVEDOR_BOLETO_CLOUD
    titulo.boleto_linha_digitavel = (emitido.linha_digitavel or "")[:60] or None
    titulo.boleto_codigo_barras = (emitido.codigo_barras or "")[:60] or None
    titulo.boleto_pix_copia_cola = emitido.pix_copia_cola
    titulo.boleto_status = (emitido.status or "emitido")[:40]
    titulo.boleto_gerado_em = datetime.now(timezone.utc)
    titulo.boleto_ultimo_erro = None

    if fatura is not None:
        if emitido.linha_digitavel:
            fatura.boleto_linha_digitavel = emitido.linha_digitavel[:60]
        pdf = emitido.pdf_bytes
        if pdf is None and hasattr(provedor, "baixar_pdf"):
            try:
                pdf = provedor.baixar_pdf(emitido.token)
            except BoletoCloudErro as e:
                titulo.boleto_ultimo_erro = f"Boleto criado, mas o PDF falhou: {e.mensagem}"[:2000]
                pdf = None
        if pdf:
            fat_svc.gravar_anexo(
                db,
                fatura,
                tipo=ANEXO_BOLETO,
                data=pdf,
                nome_original=f"boleto-titulo-{titulo.id}.pdf",
                content_type="application/pdf",
                ator=ator,
            )

    db.flush()
    return ResultadoGeracaoBoleto(titulo=_titulo_carregado(db, titulo.id), ok=True)


def cancelar_boleto_titulo(
    db: Session,
    titulo: TituloReceber,
    *,
    provedor_override=None,
) -> None:
    """Best-effort: baixa/cancela no BC se houver token. Não falha o cancelamento local."""
    token = (titulo.boleto_token or "").strip()
    if not token:
        return
    try:
        cred = resolver_credenciais(db)
        provedor = provedor_override or get_provedor(api_key=cred.api_key, api_base_url=cred.api_base_url)
        provedor.cancelar(token)
        titulo.boleto_status = "cancelado"
        db.flush()
    except Exception as e:
        logger.info(
            "boleto_cancelar_provedor_falhou titulo=%s err=%s",
            titulo.id,
            type(e).__name__,
        )
        titulo.boleto_ultimo_erro = f"Cancelamento local ok; BC: {type(e).__name__}"[:500]
        db.flush()
