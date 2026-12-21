"""Fatura interna: geração mensal e aprovação do financeiro (#326)."""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.audit import registrar_audit
from app.models.comercial_contrato import (
    CONTRATO_ASSINADO,
    SETUP_MOMENTO_ASSINATURA,
    SETUP_MOMENTO_DATA_COMBINADA,
    SETUP_MOMENTO_ISENTO,
    SETUP_MOMENTO_PRIMEIRA_MENSALIDADE,
    Contrato,
)
from app.models.crm import CrmNegociacaoCnpjLinha
from app.models.empresa import Empresa
from app.models.atendente import Atendente
from app.models.faturamento import (
    ANEXO_BOLETO,
    ANEXO_NFSE_PDF,
    ANEXO_TIPOS,
    ANEXO_TIPOS_NFSE,
    DIA_VENCIMENTO_MAX,
    DIA_VENCIMENTO_MIN,
    FATURA_AGUARDANDO,
    FATURA_APROVADA,
    FATURA_CANCELADA,
    FATURA_REJEITADA,
    GATILHO_DATA_INICIO,
    GATILHO_DIAS_APOS_ASSINATURA,
    GATILHO_DIAS_APOS_MARCO,
    GATILHO_OPCOES,
    GATILHO_TICKET_IMPLANTACAO_FECHADO,
    TITULO_ABERTO,
    TITULO_CANCELADO,
    TITULO_PAGO,
    TITULO_STATUS_FILTRO,
    TITULO_TIPO_IMPLANTACAO,
    TITULO_TIPO_MENSALIDADE,
    TITULO_TIPO_MULTA,
    TITULO_TIPOS,
    TITULO_VENCIDO,
    VENCIMENTO_DIA_PADRAO,
    Fatura,
    FaturaAnexo,
    FaturamentoPolitica,
    TituloReceber,
)
from app.services import faturamento_anexo_storage as anexo_storage
from app.services.permissao_grupos import tem_permissao

TZ_SP = ZoneInfo("America/Sao_Paulo")
_COMPETENCIA_RE = re.compile(r"^(\d{4})-(\d{2})$")

# Baixa sem boleto (#1387): exceção auditada só para quem aprova fatura.
SEM_BOLETO_MOTIVO_MIN = 10
SEM_BOLETO_MOTIVO_MAX = 500
SEM_BOLETO_PREFIXO = "Baixa sem boleto:"


def competencia_atual(hoje: date | None = None) -> str:
    d = hoje or datetime.now(TZ_SP).date()
    return f"{d.year:04d}-{d.month:02d}"


def validar_competencia(valor: str | None) -> str:
    raw = (valor or competencia_atual()).strip()
    m = _COMPETENCIA_RE.match(raw)
    if not m:
        raise HTTPException(status_code=400, detail="Competência inválida. Use YYYY-MM.")
    ano, mes = int(m.group(1)), int(m.group(2))
    if mes < 1 or mes > 12:
        raise HTTPException(status_code=400, detail="Competência inválida. Use YYYY-MM.")
    return f"{ano:04d}-{mes:02d}"


def vencimento_da_competencia(competencia: str, dia: int = VENCIMENTO_DIA_PADRAO) -> date:
    """Dia D do mês seguinte à competência (fatura de agosto vence em 10/09 por padrão).

    `dia` vem da política da instância (ou do override do contrato), nunca solto no job (#1339).
    """
    ano, mes = (int(p) for p in competencia.split("-"))
    if mes == 12:
        ano, mes = ano + 1, 1
    else:
        mes += 1
    ultimo = calendar.monthrange(ano, mes)[1]
    return date(ano, mes, min(max(dia, DIA_VENCIMENTO_MIN), min(DIA_VENCIMENTO_MAX, ultimo)))


def garantir_politica(db: Session) -> FaturamentoPolitica:
    """Singleton da política de faturamento; semente = perfil atual (dia 10, data_inicio)."""
    row = db.query(FaturamentoPolitica).order_by(FaturamentoPolitica.id.asc()).first()
    if row:
        return row
    row = FaturamentoPolitica(
        id=1,
        dia_vencimento=VENCIMENTO_DIA_PADRAO,
        gatilho=GATILHO_DATA_INICIO,
        gatilho_dias=0,
        proporcional_primeira_fatura=False,
    )
    db.add(row)
    db.flush()
    return row


def atualizar_politica(db: Session, data) -> FaturamentoPolitica:
    row = garantir_politica(db)
    payload = data.model_dump(exclude_unset=True)
    if payload.get("dia_vencimento") is not None:
        dia = int(payload["dia_vencimento"])
        if dia < DIA_VENCIMENTO_MIN or dia > DIA_VENCIMENTO_MAX:
            raise HTTPException(status_code=400, detail="Dia de vencimento deve ficar entre 1 e 28.")
        row.dia_vencimento = dia
    if payload.get("gatilho") is not None:
        gatilho = str(payload["gatilho"]).strip()
        if gatilho not in GATILHO_OPCOES:
            raise HTTPException(status_code=400, detail="Gatilho de mensalidade inválido.")
        row.gatilho = gatilho
    if payload.get("gatilho_dias") is not None:
        row.gatilho_dias = int(payload["gatilho_dias"])
    if payload.get("proporcional_primeira_fatura") is not None:
        row.proporcional_primeira_fatura = bool(payload["proporcional_primeira_fatura"])
    # Encargos do boleto: null limpa (volta ao padrão da conta no provedor).
    if "boleto_multa_percentual" in payload:
        row.boleto_multa_percentual = payload["boleto_multa_percentual"]
    if "boleto_juros_mes_percentual" in payload:
        row.boleto_juros_mes_percentual = payload["boleto_juros_mes_percentual"]
    if "boleto_desconto_percentual" in payload:
        row.boleto_desconto_percentual = payload["boleto_desconto_percentual"]
    if "boleto_desconto_dias_antes" in payload:
        row.boleto_desconto_dias_antes = payload["boleto_desconto_dias_antes"]
    db.flush()
    return row


def politica_para_read(db: Session) -> dict:
    row = garantir_politica(db)
    return {
        "dia_vencimento": row.dia_vencimento,
        "gatilho": row.gatilho or GATILHO_DATA_INICIO,
        "gatilho_dias": int(row.gatilho_dias or 0),
        "proporcional_primeira_fatura": bool(row.proporcional_primeira_fatura),
        "boleto_multa_percentual": row.boleto_multa_percentual,
        "boleto_juros_mes_percentual": row.boleto_juros_mes_percentual,
        "boleto_desconto_percentual": row.boleto_desconto_percentual,
        "boleto_desconto_dias_antes": row.boleto_desconto_dias_antes,
    }


def dia_vencimento_do_contrato(db: Session, contrato: Contrato, *, politica: FaturamentoPolitica | None = None) -> int:
    """Override do contrato (negociação) vence a política da instância; fallback dia 10."""
    override = getattr(contrato, "dia_vencimento_override", None)
    if override is not None and DIA_VENCIMENTO_MIN <= int(override) <= DIA_VENCIMENTO_MAX:
        return int(override)
    pol = politica or garantir_politica(db)
    dia = int(pol.dia_vencimento or VENCIMENTO_DIA_PADRAO)
    if dia < DIA_VENCIMENTO_MIN or dia > DIA_VENCIMENTO_MAX:
        return VENCIMENTO_DIA_PADRAO
    return dia


def vencimento_da_fatura(
    db: Session,
    contrato: Contrato,
    competencia: str,
    *,
    politica: FaturamentoPolitica | None = None,
) -> date:
    return vencimento_da_competencia(competencia, dia_vencimento_do_contrato(db, contrato, politica=politica))



def _linha_contrato(db: Session, contrato: Contrato) -> CrmNegociacaoCnpjLinha | None:
    if contrato.linha:
        return contrato.linha
    return db.query(CrmNegociacaoCnpjLinha).filter(CrmNegociacaoCnpjLinha.id == contrato.negociacao_linha_cnpj_id).first()


def _anexo_para_read(a: FaturaAnexo) -> dict:
    return {
        "id": a.id,
        "tipo": a.tipo,
        "nome_original": a.nome_original,
        "content_type": a.content_type,
        "tamanho_bytes": a.tamanho_bytes,
        "created_at": a.created_at,
    }


def _hoje() -> date:
    return datetime.now(TZ_SP).date()


def _data_local(momento: datetime | None) -> date | None:
    """Data de calendário no fuso da instância.

    Colunas `DateTime(timezone=True)` chegam em UTC (no SQLite, naive): usar
    `.date()` direto faz a assinatura feita depois das 21h de São Paulo contar
    como o dia seguinte e atrasar setup/gatilho da mensalidade em um dia.
    """
    if momento is None:
        return None
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.astimezone(TZ_SP).date()


def status_titulo_efetivo(row: TituloReceber, hoje: date | None = None) -> str:
    if row.status == TITULO_ABERTO and row.vencimento < (hoje or _hoje()):
        return TITULO_VENCIDO
    return row.status


def fatura_tem_boleto(fatura: Fatura | None) -> bool:
    """A fatura tem o PDF do boleto anexado (independe da NFS-e)."""
    return fatura is not None and any(a.tipo == ANEXO_BOLETO for a in (fatura.anexos or []))


def titulo_para_read(db: Session, row: TituloReceber) -> dict:
    fatura = row.fatura
    contrato = fatura.contrato if fatura else None
    if contrato is None and row.contrato_id:
        contrato = db.query(Contrato).filter(Contrato.id == row.contrato_id).first()
    empresa = row.empresa
    if empresa is None and row.empresa_id:
        empresa = db.query(Empresa).filter(Empresa.id == row.empresa_id).first()
    if empresa is None and fatura is not None:
        empresa = fatura.empresa
    linha = _linha_contrato(db, contrato) if contrato else None
    return {
        "id": row.id,
        "fatura_id": row.fatura_id,
        "contrato_id": row.contrato_id,
        "empresa_id": row.empresa_id,
        "empresa_nome": empresa.nome if empresa else None,
        "rede_id": empresa.rede_id if empresa else None,
        "rede_nome": empresa.rede.nome if empresa and empresa.rede else None,
        "cnpj": linha.cnpj if linha else (empresa.cnpj_cpf if empresa else None),
        "razao_social": (linha.razao_social if linha else None) or (empresa.razao_social if empresa else None),
        "tipo": row.tipo or TITULO_TIPO_MENSALIDADE,
        "competencia": row.competencia,
        "valor": row.valor,
        "vencimento": row.vencimento,
        "status": status_titulo_efetivo(row),
        "status_persistido": row.status,
        "pago_em": row.pago_em,
        "valor_pago": row.valor_pago,
        "baixa_observacao": row.baixa_observacao,
        "baixado_por_id": row.baixado_por_id,
        "baixado_por_nome": row.baixado_por.nome if row.baixado_por else None,
        "baixado_em": row.baixado_em,
        "tem_boleto": fatura_tem_boleto(fatura),
        "boleto_provedor": row.boleto_provedor,
        "boleto_linha_digitavel": row.boleto_linha_digitavel
        or (fatura.boleto_linha_digitavel if fatura else None),
        "boleto_codigo_barras": row.boleto_codigo_barras,
        "boleto_pix_copia_cola": row.boleto_pix_copia_cola,
        "boleto_status": row.boleto_status,
        "boleto_gerado_em": row.boleto_gerado_em,
        "boleto_ultimo_erro": row.boleto_ultimo_erro,
        "boleto_gerado": bool((row.boleto_token or "").strip()),
    }


def garantir_titulo_da_fatura(db: Session, fatura: Fatura) -> TituloReceber:
    existente = fatura.titulo or db.query(TituloReceber).filter(TituloReceber.fatura_id == fatura.id).first()
    if existente:
        return existente
    row = TituloReceber(
        fatura_id=fatura.id,
        contrato_id=fatura.contrato_id,
        empresa_id=fatura.empresa_id,
        tipo=TITULO_TIPO_MENSALIDADE,
        competencia=fatura.competencia,
        valor=fatura.valor,
        vencimento=fatura.vencimento,
        status=TITULO_ABERTO,
    )
    db.add(row)
    db.flush()
    fatura.titulo = row
    return row


def _data_do_momento_setup(db: Session, contrato: Contrato) -> date | None:
    """Data em que a taxa de implantação vira título; None = não vira (isento/indefinido)."""
    momento = (getattr(contrato, "setup_momento", None) or "").strip()
    if contrato.setup_isento or momento in ("", SETUP_MOMENTO_ISENTO):
        return None
    valor = contrato.setup_valor
    if valor is None or Decimal(str(valor)) <= 0:
        return None
    if momento == SETUP_MOMENTO_ASSINATURA:
        if contrato.assinado_em is not None:
            return _data_local(contrato.assinado_em)
        if contrato.status == CONTRATO_ASSINADO:
            return contrato.data_inicio
        return None
    if momento == SETUP_MOMENTO_DATA_COMBINADA:
        return contrato.setup_data_combinada
    if momento == SETUP_MOMENTO_PRIMEIRA_MENSALIDADE:
        primeira = (
            db.query(Fatura)
            .filter(Fatura.contrato_id == contrato.id, Fatura.status == FATURA_APROVADA)
            .order_by(Fatura.competencia.asc())
            .first()
        )
        if primeira is None:
            return None
        if primeira.aprovada_em is not None:
            return _data_local(primeira.aprovada_em)
        return primeira.vencimento
    return None


def garantir_titulo_setup(db: Session, contrato: Contrato, *, hoje: date | None = None) -> TituloReceber | None:
    """Cria (uma única vez) o título de implantação quando o momento definido no contrato chega (#1342)."""
    existente = (
        db.query(TituloReceber)
        .filter(
            TituloReceber.contrato_id == contrato.id,
            TituloReceber.tipo == TITULO_TIPO_IMPLANTACAO,
        )
        .first()
    )
    if existente is not None:
        return None
    momento_data = _data_do_momento_setup(db, contrato)
    if momento_data is None:
        return None
    referencia = hoje or _hoje()
    if momento_data > referencia:
        return None
    pol = garantir_politica(db)
    dia = dia_vencimento_do_contrato(db, contrato, politica=pol)
    competencia = f"{momento_data.year:04d}-{momento_data.month:02d}"
    row = TituloReceber(
        fatura_id=None,
        contrato_id=contrato.id,
        empresa_id=contrato.empresa_id,
        tipo=TITULO_TIPO_IMPLANTACAO,
        competencia=competencia,
        valor=Decimal(str(contrato.setup_valor)),
        vencimento=vencimento_da_competencia(competencia, dia=dia),
        status=TITULO_ABERTO,
    )
    db.add(row)
    db.flush()
    return row


def garantir_titulos_setup(db: Session, *, hoje: date | None = None) -> int:
    """Varre os contratos faturáveis e cria os títulos de implantação vencidos (idempotente)."""
    criados = 0
    for contrato in _contratos_faturaveis(db):
        if garantir_titulo_setup(db, contrato, hoje=hoje) is not None:
            criados += 1
    return criados


def garantir_titulo_multa(
    db: Session,
    contrato: Contrato,
    estimativa: dict,
    *,
    hoje: date | None = None,
) -> TituloReceber | None:
    """Cria (uma única vez) o título da multa de rescisão (#1386).

    Título avulso (`fatura_id` nulo), igual ao de implantação (#1342). A
    rescisão chama esta função **depois** de `cancelar_pendencias_do_contrato`
    para a multa não nascer cancelada. Se já existe multa do contrato, devolve
    `None` — o índice único parcial é a defesa final contra duplicidade.

    Contrato sem `empresa_id` gera título sem empresa (aparece na lista geral
    do A receber, não nos filtros por empresa) — caso raro de cadastro
    incompleto; a cobrança continua existindo.
    """
    if not estimativa or not estimativa.get("aplicavel"):
        return None
    valor = estimativa.get("valor_estimado")
    if valor is None or Decimal(str(valor)) <= 0:
        return None
    existente = titulo_multa_do_contrato(db, contrato.id)
    if existente is not None:
        return None
    competencia = competencia_atual(hoje)
    dia = dia_vencimento_do_contrato(db, contrato, politica=garantir_politica(db))
    row = TituloReceber(
        fatura_id=None,
        contrato_id=contrato.id,
        empresa_id=contrato.empresa_id,
        tipo=TITULO_TIPO_MULTA,
        competencia=competencia,
        valor=Decimal(str(valor)),
        vencimento=vencimento_da_competencia(competencia, dia=dia),
        status=TITULO_ABERTO,
    )
    db.add(row)
    db.flush()
    return row


def _titulo_multa_payload(row: TituloReceber) -> dict:
    return {
        "id": row.id,
        "valor": row.valor,
        "vencimento": row.vencimento,
        "status": status_titulo_efetivo(row),
    }


def titulo_multa_do_contrato(db: Session, contrato_id: int) -> dict | None:
    """Título da multa de rescisão do contrato, se já criado (#1386)."""
    row = (
        db.query(TituloReceber)
        .filter(
            TituloReceber.contrato_id == contrato_id,
            TituloReceber.tipo == TITULO_TIPO_MULTA,
        )
        .first()
    )
    return _titulo_multa_payload(row) if row is not None else None


def titulos_multa_por_contrato(db: Session, contrato_ids: list[int]) -> dict[int, dict]:
    """Mapa contrato_id -> título da multa numa única consulta (#1386).

    Usado nas listagens para não pagar uma query por contrato.
    """
    ids = [cid for cid in contrato_ids if cid is not None]
    if not ids:
        return {}
    rows = (
        db.query(TituloReceber)
        .filter(
            TituloReceber.contrato_id.in_(ids),
            TituloReceber.tipo == TITULO_TIPO_MULTA,
        )
        .all()
    )
    return {row.contrato_id: _titulo_multa_payload(row) for row in rows}


def documentos_completos(row: Fatura) -> bool:
    tipos = {a.tipo for a in (row.anexos or [])}
    if ANEXO_BOLETO not in tipos:
        return False
    if bool(row.emite_nfse) and ANEXO_NFSE_PDF not in tipos:
        return False
    return True


def fatura_para_read(db: Session, row: Fatura) -> dict:
    contrato = row.contrato
    if contrato is None and row.contrato_id:
        contrato = db.query(Contrato).filter(Contrato.id == row.contrato_id).first()
    empresa = row.empresa
    if empresa is None and row.empresa_id:
        empresa = db.query(Empresa).filter(Empresa.id == row.empresa_id).first()
    linha = _linha_contrato(db, contrato) if contrato else None
    anexos = sorted(row.anexos or [], key=lambda a: (a.tipo, a.id))
    return {
        "id": row.id,
        "contrato_id": row.contrato_id,
        "empresa_id": row.empresa_id,
        "empresa_nome": empresa.nome if empresa else None,
        "cnpj": linha.cnpj if linha else (empresa.cnpj_cpf if empresa else None),
        "razao_social": (linha.razao_social if linha else None) or (empresa.razao_social if empresa else None),
        "competencia": row.competencia,
        "valor": row.valor,
        "vencimento": row.vencimento,
        "periodo_inicio": row.periodo_inicio,
        "periodo_fim": row.periodo_fim,
        "emite_nfse": bool(row.emite_nfse),
        "status": row.status,
        "rejeicao_motivo": row.rejeicao_motivo,
        "gerada_em": row.gerada_em,
        "aprovada_por_id": row.aprovada_por_id,
        "aprovada_por_nome": row.aprovada_por.nome if row.aprovada_por else None,
        "aprovada_em": row.aprovada_em,
        "boleto_linha_digitavel": row.boleto_linha_digitavel,
        "boleto_nosso_numero": row.boleto_nosso_numero,
        "nfse_numero": row.nfse_numero,
        "documentos_completos": documentos_completos(row),
        "anexos": [_anexo_para_read(a) for a in anexos],
        "titulo": titulo_para_read(db, row.titulo) if row.titulo else None,
    }


def _contratos_faturaveis(db: Session) -> list[Contrato]:
    """Um contrato assinado por linha. O mais recente inclui a mudança e é o que fatura."""
    rows = (
        db.query(Contrato)
        .options(joinedload(Contrato.linha))
        .filter(Contrato.status == CONTRATO_ASSINADO, Contrato.empresa_id.isnot(None))
        .order_by(Contrato.id.asc())
        .all()
    )
    por_linha: dict[int, Contrato] = {}
    for row in rows:
        por_linha[row.negociacao_linha_cnpj_id] = row
    return list(por_linha.values())


def _emite_nfse_empresa(db: Session, empresa_id: int | None) -> bool:
    if not empresa_id:
        return True
    emp = db.query(Empresa).filter(Empresa.id == empresa_id).first()
    if emp is None:
        return True
    return bool(getattr(emp, "emite_nfse", True))


MOTIVO_AGUARDANDO_PRIMEIRA_VENDA = "aguardando_primeira_venda"
MOTIVO_AGUARDANDO_IMPLANTACAO = "aguardando_fechamento_implantacao"


def _ticket_implantacao_fechado_em(db: Session, contrato_id: int) -> date | None:
    """Data de fechamento do ticket de implantação do contrato (#1339)."""
    from app.models.ticket import Ticket

    row = (
        db.query(Ticket)
        .filter(Ticket.contrato_id == contrato_id)
        .order_by(Ticket.id.asc())
        .first()
    )
    if row is None or row.fechado_em is None:
        return None
    return row.fechado_em.date()


def inicio_da_mensalidade(
    db: Session,
    contrato: Contrato,
    *,
    politica: FaturamentoPolitica | None = None,
) -> tuple[date | None, str | None]:
    """Data em que a mensalidade começa a contar e, se ainda não pode nascer, o motivo.

    Ordem: override do contrato (negociação) > gatilho da instância. Devolve
    `(None, motivo)` quando o gatilho depende de um marco que ainda não aconteceu —
    a fatura não nasce e a tela sinaliza em vez de silenciar (#1340).
    """
    override = getattr(contrato, "inicio_mensalidade_override", None)
    if override is not None:
        return override, None
    pol = politica or garantir_politica(db)
    gatilho = pol.gatilho or GATILHO_DATA_INICIO
    dias = max(int(pol.gatilho_dias or 0), 0)
    if gatilho == GATILHO_DIAS_APOS_MARCO:
        marco = getattr(contrato, "primeira_venda_pdv", None)
        if marco is None:
            return None, MOTIVO_AGUARDANDO_PRIMEIRA_VENDA
        base = marco
    elif gatilho == GATILHO_TICKET_IMPLANTACAO_FECHADO:
        base = _ticket_implantacao_fechado_em(db, contrato.id)
        if base is None:
            return None, MOTIVO_AGUARDANDO_IMPLANTACAO
    elif gatilho == GATILHO_DIAS_APOS_ASSINATURA:
        base = _data_local(contrato.assinado_em) or contrato.data_inicio
    else:
        base = contrato.data_inicio
    if base is None:
        return None, None
    return base + timedelta(days=dias), None


def _competencia_antes_inicio(inicio: date | None, competencia: str) -> bool:
    if inicio is None:
        return False
    return competencia < f"{inicio.year:04d}-{inicio.month:02d}"


def _dia_vencimento_anterior(vencimento: date, dia: int) -> date:
    """Mesmo dia D do mês anterior ao vencimento (início do ciclo da mensalidade)."""
    ano, mes = vencimento.year, vencimento.month - 1
    if mes == 0:
        ano, mes = ano - 1, 12
    ultimo = calendar.monthrange(ano, mes)[1]
    return date(ano, mes, min(dia, ultimo))


def _valor_e_periodo_da_fatura(
    contrato: Contrato,
    competencia: str,
    *,
    inicio: date | None,
    vencimento: date,
    dia: int,
    proporcional: bool,
) -> tuple[Decimal, date, date]:
    """Valor e período coberto; primeira fatura proporcional quando a flag está ligada (#1341).

    Convenção: dias corridos do início até o dia anterior ao vencimento, divididos pelos
    dias do ciclo (do dia D do mês anterior ao vencimento), arredondando com 2 casas.
    Início no próprio dia D (ou antes do início do ciclo) = fatura cheia.
    """
    valor_cheio = Decimal(str(contrato.valor_mensalidade or 0))
    ciclo_inicio = _dia_vencimento_anterior(vencimento, dia)
    ciclo_fim = vencimento - timedelta(days=1)
    primeira = inicio is not None and f"{inicio.year:04d}-{inicio.month:02d}" == competencia
    if proporcional and primeira:
        dias_ciclo = (vencimento - ciclo_inicio).days
        dias = (vencimento - inicio).days
        if 0 < dias < dias_ciclo:
            valor = (valor_cheio * Decimal(dias) / Decimal(dias_ciclo)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            return valor, inicio, vencimento - timedelta(days=1)
    return valor_cheio, ciclo_inicio, ciclo_fim


def _limpar_documentos(db: Session, row: Fatura) -> None:
    for a in list(row.anexos or []):
        anexo_storage.apagar_arquivo(a.storage_key)
        db.delete(a)
    row.anexos = []
    row.boleto_linha_digitavel = None
    row.boleto_nosso_numero = None
    row.nfse_numero = None


def _preencher_fatura(
    db: Session,
    row: Fatura,
    contrato: Contrato,
    competencia: str,
    *,
    politica: FaturamentoPolitica | None = None,
    inicio: date | None = None,
) -> None:
    pol = politica or garantir_politica(db)
    dia = dia_vencimento_do_contrato(db, contrato, politica=pol)
    vencimento = vencimento_da_competencia(competencia, dia=dia)
    inicio_efetivo = inicio
    if inicio_efetivo is None:
        inicio_efetivo, _ = inicio_da_mensalidade(db, contrato, politica=pol)
    valor, periodo_inicio, periodo_fim = _valor_e_periodo_da_fatura(
        contrato,
        competencia,
        inicio=inicio_efetivo,
        vencimento=vencimento,
        dia=dia,
        proporcional=bool(pol.proporcional_primeira_fatura),
    )
    row.contrato_id = contrato.id
    row.empresa_id = contrato.empresa_id
    row.competencia = competencia
    row.valor = valor
    row.vencimento = vencimento
    row.periodo_inicio = periodo_inicio
    row.periodo_fim = periodo_fim
    row.emite_nfse = _emite_nfse_empresa(db, contrato.empresa_id)
    row.status = FATURA_AGUARDANDO
    row.rejeicao_motivo = None
    row.aprovada_por_id = None
    row.aprovada_em = None
    row.gerada_em = datetime.now(timezone.utc)
    _limpar_documentos(db, row)


def obter_fatura(db: Session, fatura_id: int) -> Fatura:
    row = (
        db.query(Fatura)
        .options(
            joinedload(Fatura.contrato).joinedload(Contrato.linha),
            joinedload(Fatura.empresa),
            joinedload(Fatura.aprovada_por),
            joinedload(Fatura.anexos),
            joinedload(Fatura.titulo).joinedload(TituloReceber.baixado_por),
        )
        .filter(Fatura.id == fatura_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Fatura não encontrada.")
    return row


def listar_faturas(
    db: Session,
    *,
    competencia: str | None,
    status_filtro: str | None,
    emite_nfse: bool | None = None,
) -> list[Fatura]:
    q = db.query(Fatura).options(
        joinedload(Fatura.contrato).joinedload(Contrato.linha),
        joinedload(Fatura.empresa),
        joinedload(Fatura.aprovada_por),
        joinedload(Fatura.anexos),
        joinedload(Fatura.titulo).joinedload(TituloReceber.baixado_por),
    )
    if competencia:
        q = q.filter(Fatura.competencia == validar_competencia(competencia))
    if status_filtro:
        q = q.filter(Fatura.status == status_filtro.strip())
    if emite_nfse is not None:
        q = q.filter(Fatura.emite_nfse.is_(emite_nfse))
    return q.order_by(Fatura.competencia.desc(), Fatura.id.desc()).all()


def listar_contratos_elegiveis(db: Session) -> list[dict]:
    out: list[dict] = []
    politica = garantir_politica(db)
    for c in _contratos_faturaveis(db):
        emp = db.query(Empresa).filter(Empresa.id == c.empresa_id).first() if c.empresa_id else None
        linha = _linha_contrato(db, c)
        inicio, motivo = inicio_da_mensalidade(db, c, politica=politica)
        rede = getattr(emp, "rede", None) if emp is not None else None
        out.append(
            {
                "id": c.id,
                "empresa_id": c.empresa_id,
                "empresa_nome": emp.nome if emp else None,
                "cnpj": linha.cnpj if linha else (emp.cnpj_cpf if emp else None),
                "razao_social": (linha.razao_social if linha else None) or (emp.razao_social if emp else None),
                "valor_mensalidade": c.valor_mensalidade,
                "dia_vencimento": dia_vencimento_do_contrato(db, c, politica=politica),
                "inicio_mensalidade": inicio,
                "aguardando_motivo": motivo,
                "rede_id": emp.rede_id if emp else None,
                "rede_nome": rede.nome if rede else None,
            }
        )
    return out


def gerar_fatura_contrato(db: Session, contrato_id: int, competencia: str | None) -> tuple[Fatura, bool]:
    comp = validar_competencia(competencia)
    contrato = (
        db.query(Contrato)
        .options(joinedload(Contrato.linha))
        .filter(Contrato.id == contrato_id)
        .first()
    )
    if not contrato:
        raise HTTPException(status_code=404, detail="Contrato não encontrado.")
    if contrato.status != CONTRATO_ASSINADO or not contrato.empresa_id:
        raise HTTPException(status_code=400, detail="Só contratos assinados com empresa vinculada geram fatura.")
    politica = garantir_politica(db)
    inicio, motivo = inicio_da_mensalidade(db, contrato, politica=politica)
    if motivo:
        raise HTTPException(
            status_code=400,
            detail={
                MOTIVO_AGUARDANDO_PRIMEIRA_VENDA: "Mensalidade aguardando a data da primeira venda no PDV.",
                MOTIVO_AGUARDANDO_IMPLANTACAO: "Mensalidade aguardando o fechamento do ticket de implantação.",
            }.get(motivo, "Mensalidade ainda não começou."),
        )
    if _competencia_antes_inicio(inicio, comp):
        raise HTTPException(status_code=400, detail="Competência anterior ao início do contrato.")
    existente = db.query(Fatura).filter(Fatura.contrato_id == contrato.id, Fatura.competencia == comp).first()
    if existente:
        if existente.status == FATURA_APROVADA:
            raise HTTPException(status_code=400, detail="Já existe fatura aprovada desta competência.")
        if existente.status == FATURA_CANCELADA:
            raise HTTPException(status_code=400, detail="Fatura desta competência está cancelada.")
        if existente.status == FATURA_AGUARDANDO:
            return existente, False
        _preencher_fatura(db, existente, contrato, comp, politica=politica)
        db.flush()
        return existente, False
    row = Fatura()
    _preencher_fatura(db, row, contrato, comp, politica=politica)
    db.add(row)
    db.flush()
    return row, True


def _preencher_fatura_empresa(
    db: Session,
    row: Fatura,
    empresa: Empresa,
    competencia: str,
    valor: Decimal,
    *,
    vencimento: date,
    periodo_inicio: date | None = None,
    periodo_fim: date | None = None,
) -> None:
    """Preenche fatura avulsa sem contrato (#1496) — datas e valor informados pelo financeiro."""
    row.contrato_id = None
    row.empresa_id = empresa.id
    row.competencia = competencia
    row.valor = Decimal(str(valor)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    row.vencimento = vencimento
    row.periodo_inicio = periodo_inicio
    row.periodo_fim = periodo_fim
    row.emite_nfse = _emite_nfse_empresa(db, empresa.id)
    row.status = FATURA_AGUARDANDO
    row.rejeicao_motivo = None
    row.aprovada_por_id = None
    row.aprovada_em = None
    row.gerada_em = datetime.now(timezone.utc)
    _limpar_documentos(db, row)


def gerar_fatura_empresa(
    db: Session,
    empresa_id: int,
    competencia: str | None,
    valor: Decimal,
    *,
    vencimento: date,
    periodo_inicio: date | None = None,
    periodo_fim: date | None = None,
) -> tuple[Fatura, bool]:
    """Fatura avulsa por empresa, sem contrato no DeskRudder (#1496)."""
    comp = validar_competencia(competencia)
    empresa = db.query(Empresa).filter(Empresa.id == empresa_id).first()
    if not empresa:
        raise HTTPException(status_code=404, detail="Empresa não encontrada.")
    if not getattr(empresa, "ativo", True):
        raise HTTPException(status_code=400, detail="Empresa inativa não gera fatura.")
    valor_n = Decimal(str(valor))
    if valor_n <= 0:
        raise HTTPException(status_code=400, detail="Informe um valor maior que zero.")
    existente = (
        db.query(Fatura)
        .filter(
            Fatura.contrato_id.is_(None),
            Fatura.empresa_id == empresa.id,
            Fatura.competencia == comp,
        )
        .first()
    )
    if existente:
        if existente.status == FATURA_APROVADA:
            raise HTTPException(status_code=400, detail="Já existe fatura aprovada desta competência para a empresa.")
        if existente.status == FATURA_CANCELADA:
            raise HTTPException(status_code=400, detail="Fatura desta competência está cancelada.")
        if existente.status == FATURA_AGUARDANDO:
            return existente, False
        _preencher_fatura_empresa(
            db,
            existente,
            empresa,
            comp,
            valor_n,
            vencimento=vencimento,
            periodo_inicio=periodo_inicio,
            periodo_fim=periodo_fim,
        )
        db.flush()
        return existente, False
    row = Fatura()
    _preencher_fatura_empresa(
        db,
        row,
        empresa,
        comp,
        valor_n,
        vencimento=vencimento,
        periodo_inicio=periodo_inicio,
        periodo_fim=periodo_fim,
    )
    db.add(row)
    db.flush()
    return row, True


def gerar_competencia(
    db: Session,
    competencia: str | None,
    *,
    reabrir_rejeitadas: bool = False,
) -> tuple[str, int, int, int, int, int | None]:
    """Gera faturas da competência. O job não reabre rejeitadas; a acção manual sim."""
    comp = validar_competencia(competencia)
    politica = garantir_politica(db)
    criadas = 0
    existentes = 0
    reabertas = 0
    aguardando = 0
    audit_id: int | None = None
    for contrato in _contratos_faturaveis(db):
        inicio, motivo = inicio_da_mensalidade(db, contrato, politica=politica)
        if motivo:
            aguardando += 1
            continue
        if _competencia_antes_inicio(inicio, comp):
            continue
        existente = db.query(Fatura).filter(Fatura.contrato_id == contrato.id, Fatura.competencia == comp).first()
        if existente:
            if reabrir_rejeitadas and existente.status == FATURA_REJEITADA:
                _preencher_fatura(db, existente, contrato, comp, politica=politica, inicio=inicio)
                reabertas += 1
                if audit_id is None:
                    audit_id = existente.id
            else:
                existentes += 1
            continue
        row = Fatura()
        _preencher_fatura(db, row, contrato, comp, politica=politica, inicio=inicio)
        db.add(row)
        db.flush()
        criadas += 1
        if audit_id is None:
            audit_id = row.id
    garantir_titulos_setup(db)
    db.flush()
    return comp, criadas, existentes, reabertas, aguardando, audit_id


def processar_faturamento_mensal(db: Session) -> int:
    """Job: gera faturas novas da competência atual (idempotente; não reabre rejeitadas)."""
    _, criadas, _, _, _, _ = gerar_competencia(db, None, reabrir_rejeitadas=False)
    return criadas


def aprovar_fatura(db: Session, row: Fatura, ator: Atendente) -> Fatura:
    if row.status != FATURA_AGUARDANDO:
        raise HTTPException(status_code=400, detail="Só faturas aguardando aprovação podem ser aprovadas.")
    row.status = FATURA_APROVADA
    row.aprovada_por_id = ator.id
    row.aprovada_em = datetime.now(timezone.utc)
    row.rejeicao_motivo = None
    db.flush()
    garantir_titulo_da_fatura(db, row)
    contrato = row.contrato
    if contrato is None and row.contrato_id:
        contrato = db.query(Contrato).filter(Contrato.id == row.contrato_id).first()
    if contrato is not None:
        garantir_titulo_setup(db, contrato)
    db.flush()
    return row


def rejeitar_fatura(db: Session, row: Fatura, motivo: str) -> Fatura:
    if row.status != FATURA_AGUARDANDO:
        raise HTTPException(status_code=400, detail="Só faturas aguardando aprovação podem ser rejeitadas.")
    texto = (motivo or "").strip()
    if len(texto) < 3:
        raise HTTPException(status_code=400, detail="Informe o motivo da rejeição.")
    row.status = FATURA_REJEITADA
    row.rejeicao_motivo = texto
    row.aprovada_por_id = None
    row.aprovada_em = None
    db.flush()
    return row


def cancelar_fatura(db: Session, row: Fatura, *, motivo: str | None = None) -> Fatura:
    """Cancela a fatura do mês; título não pago vai junto para não deixar zumbi (#1324)."""
    if row.status == FATURA_CANCELADA:
        raise HTTPException(status_code=400, detail="Esta fatura já está cancelada.")
    titulo = row.titulo or db.query(TituloReceber).filter(TituloReceber.fatura_id == row.id).first()
    if titulo is not None:
        if titulo.status == TITULO_PAGO:
            raise HTTPException(
                status_code=400,
                detail="O título desta fatura está pago. Estorne a baixa antes de cancelar.",
            )
        if titulo.status != TITULO_CANCELADO:
            # Best-effort: baixa o boleto no provedor (#365).
            try:
                from app.services.cobranca.boleto_emissao import cancelar_boleto_titulo

                cancelar_boleto_titulo(db, titulo)
            except Exception:
                pass
            titulo.status = TITULO_CANCELADO
            if motivo:
                titulo.baixa_observacao = f"Cancelado: {motivo.strip()[:1000]}"
    row.status = FATURA_CANCELADA
    row.rejeicao_motivo = None
    row.aprovada_por_id = None
    row.aprovada_em = None
    db.flush()
    return row


def cancelar_titulo(db: Session, row: TituloReceber, *, motivo: str | None = None) -> TituloReceber:
    """Cancela um título em aberto/vencido. Título pago precisa de estorno antes (#1324)."""
    efetivo = status_titulo_efetivo(row)
    if efetivo == TITULO_CANCELADO:
        raise HTTPException(status_code=400, detail="Este título já está cancelado.")
    if efetivo == TITULO_PAGO:
        raise HTTPException(
            status_code=400,
            detail="Título pago: estorne a baixa antes de cancelar.",
        )
    # Best-effort: baixa o boleto no provedor (#365).
    try:
        from app.services.cobranca.boleto_emissao import cancelar_boleto_titulo

        cancelar_boleto_titulo(db, row)
    except Exception:
        pass
    row.status = TITULO_CANCELADO
    if motivo:
        row.baixa_observacao = f"Cancelado: {motivo.strip()[:1000]}"
    fatura = row.fatura or db.query(Fatura).filter(Fatura.id == row.fatura_id).first() if row.fatura_id else None
    if fatura is not None and fatura.status != FATURA_CANCELADA:
        fatura.status = FATURA_CANCELADA
        fatura.aprovada_por_id = None
        fatura.aprovada_em = None
    db.flush()
    return row


def estornar_titulo(db: Session, row: TituloReceber, *, motivo: str | None = None) -> TituloReceber:
    """Desfaz a baixa: título pago volta para aberto (o dinheiro não deve ter entrado) (#1324)."""
    if row.status != TITULO_PAGO:
        raise HTTPException(status_code=400, detail="Só títulos pagos podem ser estornados.")
    row.status = TITULO_ABERTO
    row.pago_em = None
    row.valor_pago = None
    row.baixado_por_id = None
    row.baixado_em = None
    row.baixa_observacao = f"Baixa estornada: {motivo.strip()[:1000]}" if motivo else "Baixa estornada."
    db.flush()
    return row


def cancelar_pendencias_do_contrato(db: Session, contrato: Contrato, *, desde_competencia: str | None = None) -> dict[str, int]:
    """Rescisão não deixa fatura/título do mês em aberto (#1324).

    Cancela faturas não pagas da competência atual em diante e títulos não pagos
    (mensalidade e implantação) do contrato. A multa de rescisão fica de fora
    (#1386): ela nasce depois desta chamada e não é pendência a cancelar.
    """
    comp = validar_competencia(desde_competencia)
    faturas_canceladas = 0
    for row in (
        db.query(Fatura)
        .filter(Fatura.contrato_id == contrato.id, Fatura.competencia >= comp)
        .all()
    ):
        if row.status == FATURA_CANCELADA:
            continue
        titulo = db.query(TituloReceber).filter(TituloReceber.fatura_id == row.id).first()
        if titulo is not None and titulo.status == TITULO_PAGO:
            continue
        if titulo is not None and titulo.status != TITULO_CANCELADO:
            titulo.status = TITULO_CANCELADO
        row.status = FATURA_CANCELADA
        row.rejeicao_motivo = None
        row.aprovada_por_id = None
        row.aprovada_em = None
        faturas_canceladas += 1
    titulos_cancelados = 0
    for titulo in (
        db.query(TituloReceber)
        .filter(TituloReceber.contrato_id == contrato.id)
        .all()
    ):
        if titulo.status in (TITULO_PAGO, TITULO_CANCELADO):
            continue
        if titulo.tipo == TITULO_TIPO_MULTA:
            continue  # multa da rescisão não é pendência a cancelar (#1386)
        if titulo.fatura_id is not None:
            continue  # já tratado junto da fatura
        titulo.status = TITULO_CANCELADO
        titulos_cancelados += 1
    db.flush()
    return {"faturas_canceladas": faturas_canceladas, "titulos_cancelados": titulos_cancelados}


def _exigir_aprovada(row: Fatura) -> None:
    if row.status != FATURA_APROVADA:
        raise HTTPException(status_code=400, detail="Só dá para anexar documentos em fatura aprovada.")


def _normalizar_texto_curto(valor: str | None, *, max_len: int) -> str | None:
    if valor is None:
        return None
    texto = " ".join(valor.split()).strip()
    if not texto:
        return None
    return texto[:max_len]


def _normalizar_linha_digitavel(valor: str | None) -> str | None:
    if valor is None:
        return None
    digits = re.sub(r"\D", "", valor)
    if not digits:
        return None
    if len(digits) < 44 or len(digits) > 48:
        raise HTTPException(
            status_code=400,
            detail="Linha digitável inválida. Use os números do boleto (44 a 48 dígitos).",
        )
    return digits


def atualizar_documentos(
    db: Session,
    row: Fatura,
    *,
    boleto_linha_digitavel: str | None = None,
    boleto_nosso_numero: str | None = None,
    nfse_numero: str | None = None,
) -> Fatura:
    _exigir_aprovada(row)
    if boleto_linha_digitavel is not None:
        row.boleto_linha_digitavel = _normalizar_linha_digitavel(boleto_linha_digitavel)
    if boleto_nosso_numero is not None:
        row.boleto_nosso_numero = _normalizar_texto_curto(boleto_nosso_numero, max_len=40)
    if nfse_numero is not None:
        if not row.emite_nfse and _normalizar_texto_curto(nfse_numero, max_len=40):
            raise HTTPException(status_code=400, detail="Esta fatura não emite NFS-e.")
        row.nfse_numero = _normalizar_texto_curto(nfse_numero, max_len=40)
    db.flush()
    return row


def gravar_anexo(
    db: Session,
    row: Fatura,
    *,
    tipo: str,
    data: bytes,
    nome_original: str | None,
    content_type: str | None,
    ator: Atendente,
) -> FaturaAnexo:
    _exigir_aprovada(row)
    tipo_norm = (tipo or "").strip().lower()
    if tipo_norm not in ANEXO_TIPOS:
        raise HTTPException(status_code=400, detail="Tipo de documento inválido.")
    if tipo_norm in ANEXO_TIPOS_NFSE and not row.emite_nfse:
        raise HTTPException(status_code=400, detail="Esta fatura não emite NFS-e.")
    try:
        nome, mime = anexo_storage.validar_upload(nome_original, content_type, len(data), tipo=tipo_norm)
        storage_key = anexo_storage.gravar_bytes_em_disco(data, mimetype=mime, nome_original=nome)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except OSError as e:
        raise HTTPException(status_code=500, detail="Falha ao gravar o arquivo.") from e

    existente = next((a for a in (row.anexos or []) if a.tipo == tipo_norm), None)
    if existente:
        anexo_storage.apagar_arquivo(existente.storage_key)
        existente.nome_original = nome
        existente.content_type = mime
        existente.tamanho_bytes = len(data)
        existente.storage_key = storage_key
        existente.enviado_por_id = ator.id
        db.flush()
        return existente

    anexo = FaturaAnexo(
        fatura_id=row.id,
        tipo=tipo_norm,
        nome_original=nome,
        content_type=mime,
        tamanho_bytes=len(data),
        storage_key=storage_key,
        enviado_por_id=ator.id,
    )
    db.add(anexo)
    db.flush()
    row.anexos.append(anexo)
    return anexo


def obter_anexo(db: Session, row: Fatura, anexo_id: int) -> FaturaAnexo:
    anexo = next((a for a in (row.anexos or []) if a.id == anexo_id), None)
    if anexo is None:
        raise HTTPException(status_code=404, detail="Anexo não encontrado.")
    return anexo


def remover_anexo(db: Session, row: Fatura, anexo_id: int) -> Fatura:
    _exigir_aprovada(row)
    anexo = obter_anexo(db, row, anexo_id)
    anexo_storage.apagar_arquivo(anexo.storage_key)
    db.delete(anexo)
    db.flush()
    return row


def obter_titulo(db: Session, titulo_id: int) -> TituloReceber:
    row = (
        db.query(TituloReceber)
        .options(
            joinedload(TituloReceber.fatura).joinedload(Fatura.contrato).joinedload(Contrato.linha),
            joinedload(TituloReceber.fatura).joinedload(Fatura.empresa),
            joinedload(TituloReceber.fatura).selectinload(Fatura.anexos),
            joinedload(TituloReceber.empresa),
            joinedload(TituloReceber.baixado_por),
        )
        .filter(TituloReceber.id == titulo_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Título não encontrado.")
    return row


def _filtrar_titulos(
    q,
    db: Session,
    *,
    competencia: str | None,
    status_filtro: str | None,
    rede_id: int | None = None,
    empresa_id: int | None = None,
    tipo: str | None = None,
):
    if competencia:
        q = q.filter(TituloReceber.competencia == validar_competencia(competencia))
    if rede_id is not None:
        q = q.filter(TituloReceber.empresa_id.in_(db.query(Empresa.id).filter(Empresa.rede_id == rede_id)))
    if empresa_id is not None:
        q = q.filter(TituloReceber.empresa_id == empresa_id)
    tipo_norm = (tipo or "").strip()
    if tipo_norm:
        if tipo_norm not in TITULO_TIPOS:
            raise HTTPException(status_code=400, detail="Tipo de título inválido.")
        q = q.filter(TituloReceber.tipo == tipo_norm)
    status_norm = (status_filtro or "").strip()
    hoje = _hoje()
    if status_norm:
        if status_norm not in TITULO_STATUS_FILTRO:
            raise HTTPException(status_code=400, detail="Status de título inválido.")
        if status_norm == TITULO_VENCIDO:
            q = q.filter(TituloReceber.status == TITULO_ABERTO, TituloReceber.vencimento < hoje)
        elif status_norm == TITULO_ABERTO:
            q = q.filter(TituloReceber.status == TITULO_ABERTO, TituloReceber.vencimento >= hoje)
        else:
            q = q.filter(TituloReceber.status == status_norm)
    return q


def listar_titulos(
    db: Session,
    *,
    competencia: str | None,
    status_filtro: str | None,
    rede_id: int | None = None,
    empresa_id: int | None = None,
    tipo: str | None = None,
) -> list[TituloReceber]:
    q = db.query(TituloReceber).options(
        joinedload(TituloReceber.fatura).joinedload(Fatura.contrato).joinedload(Contrato.linha),
        joinedload(TituloReceber.fatura).joinedload(Fatura.empresa),
        joinedload(TituloReceber.fatura).selectinload(Fatura.anexos),
        joinedload(TituloReceber.empresa),
        joinedload(TituloReceber.baixado_por),
    )
    q = _filtrar_titulos(
        q,
        db,
        competencia=competencia,
        status_filtro=status_filtro,
        rede_id=rede_id,
        empresa_id=empresa_id,
        tipo=tipo,
    )
    return q.order_by(TituloReceber.vencimento.asc(), TituloReceber.id.desc()).all()


def resumo_a_receber(
    db: Session,
    *,
    competencia: str | None = None,
    rede_id: int | None = None,
    empresa_id: int | None = None,
    tipo: str | None = None,
) -> dict:
    """Aging 30/60/90, a vencer e previsão do mês (#375)."""
    hoje = _hoje()
    q = db.query(TituloReceber).filter(TituloReceber.status == TITULO_ABERTO)
    q = _filtrar_titulos(
        q,
        db,
        competencia=competencia,
        status_filtro=None,
        rede_id=rede_id,
        empresa_id=empresa_id,
        tipo=tipo,
    )
    titulos = q.all()
    faixas = {
        "a_vencer": {"chave": "a_vencer", "label": "A vencer", "quantidade": 0, "valor": Decimal("0.00")},
        "vencido_1_30": {"chave": "vencido_1_30", "label": "Vencido 1–30 dias", "quantidade": 0, "valor": Decimal("0.00")},
        "vencido_31_60": {"chave": "vencido_31_60", "label": "Vencido 31–60 dias", "quantidade": 0, "valor": Decimal("0.00")},
        "vencido_61_90": {"chave": "vencido_61_90", "label": "Vencido 61–90 dias", "quantidade": 0, "valor": Decimal("0.00")},
        "vencido_90_mais": {"chave": "vencido_90_mais", "label": "Vencido 90+ dias", "quantidade": 0, "valor": Decimal("0.00")},
    }
    total_aberto = Decimal("0.00")
    total_vencido = Decimal("0.00")
    for t in titulos:
        valor = Decimal(str(t.valor or 0))
        dias = (hoje - t.vencimento).days
        if dias <= 0:
            chave = "a_vencer"
            total_aberto += valor
        else:
            total_vencido += valor
            if dias <= 30:
                chave = "vencido_1_30"
            elif dias <= 60:
                chave = "vencido_31_60"
            elif dias <= 90:
                chave = "vencido_61_90"
            else:
                chave = "vencido_90_mais"
        faixas[chave]["quantidade"] += 1
        faixas[chave]["valor"] += valor

    # Próximo vencimento (#1385): menor vencimento ainda em aberto; se só houver
    # atrasados, devolve o mais antigo (a dívida mais urgente). A ficha usa este
    # resumo em vez de baixar a lista inteira de títulos.
    vencimentos = sorted(t.vencimento for t in titulos if t.vencimento is not None)
    futuros = [v for v in vencimentos if v >= hoje]
    proximo_vencimento = futuros[0] if futuros else (vencimentos[0] if vencimentos else None)

    # Pago no ano corrente (#1385): respeita os mesmos filtros do resumo.
    inicio_ano = date(hoje.year, 1, 1)
    q_pagos = db.query(TituloReceber).filter(
        TituloReceber.status == TITULO_PAGO,
        TituloReceber.pago_em.isnot(None),
        TituloReceber.pago_em >= inicio_ano,
        TituloReceber.pago_em <= date(hoje.year, 12, 31),
    )
    q_pagos = _filtrar_titulos(
        q_pagos,
        db,
        competencia=competencia,
        status_filtro=None,
        rede_id=rede_id,
        empresa_id=empresa_id,
        tipo=tipo,
    )
    pagos = q_pagos.all()
    pago_ano = sum(
        (
            Decimal(str(t.valor_pago if t.valor_pago is not None else (t.valor or 0)))
            for t in pagos
        ),
        Decimal("0.00"),
    )

    competencia_mes = competencia_atual(hoje)
    titulos_mes = sum(
        (Decimal(str(t.valor or 0)) for t in titulos if t.competencia == competencia_mes),
        Decimal("0.00"),
    )
    contratos = [c for c in _contratos_faturaveis(db)]
    politica = garantir_politica(db)
    mensalidades_ativas = Decimal("0.00")
    for c in contratos:
        if rede_id is not None or empresa_id is not None:
            emp = db.query(Empresa).filter(Empresa.id == c.empresa_id).first() if c.empresa_id else None
            if empresa_id is not None and c.empresa_id != empresa_id:
                continue
            if rede_id is not None and (emp is None or emp.rede_id != rede_id):
                continue
        inicio, _ = inicio_da_mensalidade(db, c, politica=politica)
        if inicio is not None and _competencia_antes_inicio(inicio, competencia_mes):
            continue
        mensalidades_ativas += Decimal(str(c.valor_mensalidade or 0))
    return {
        "competencia": competencia_mes,
        "total_aberto": total_aberto,
        "total_vencido": total_vencido,
        "quantidade_titulos": len(titulos),
        "faixas": list(faixas.values()),
        "proximo_vencimento": proximo_vencimento,
        "pago_ano": pago_ano,
        "pago_ano_quantidade": len(pagos),
        "previsao_mes": {
            "competencia": competencia_mes,
            "titulos": titulos_mes,
            "mensalidades_ativas": mensalidades_ativas,
            "total": titulos_mes + mensalidades_ativas,
        },
    }


def _csv_seguro(valor: object) -> object:
    """Neutraliza fórmula de planilha (CSV injection) em campos de texto.

    Nome de cliente/rede vem do cadastro e pode começar com `=`, `+`, `-` ou `@`;
    no Excel isso viraria fórmula. Prefixar com `'` mantém o texto literal.
    Só é aplicado a colunas de texto — números e datas seguem numéricos.
    """
    if isinstance(valor, str) and valor[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + valor
    return valor


def titulos_csv(db: Session, *, competencia: str | None, status_filtro: str | None,
                # #1386: a coluna Tipo pode trazer "multa" (título avulso da rescisão).
                rede_id: int | None, empresa_id: int | None, tipo: str | None) -> str:
    """CSV do A receber com os mesmos filtros da lista (#375). Separador ';' para Excel pt-BR."""
    import csv
    import io

    rows = listar_titulos(
        db,
        competencia=competencia,
        status_filtro=status_filtro,
        rede_id=rede_id,
        empresa_id=empresa_id,
        tipo=tipo,
    )
    hoje = _hoje()
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(
        [
            "Tipo",
            "Cliente",
            "CNPJ",
            "Rede",
            "Contrato",
            "Competência",
            "Valor",
            "Vencimento",
            "Status",
            "Dias em atraso",
            "Pago em",
            "Valor pago",
        ]
    )
    for row in rows:
        dados = titulo_para_read(db, row)
        status = dados["status"]
        atraso = max((hoje - row.vencimento).days, 0) if status == TITULO_VENCIDO else 0
        tipo_titulo = row.tipo or TITULO_TIPO_MENSALIDADE
        if tipo_titulo not in TITULO_TIPOS:
            tipo_titulo = TITULO_TIPO_MENSALIDADE
        writer.writerow(
            [
                tipo_titulo,
                _csv_seguro(dados.get("razao_social") or dados.get("empresa_nome") or ""),
                _csv_seguro(dados.get("cnpj") or ""),
                _csv_seguro(dados.get("rede_nome") or ""),
                row.contrato_id,
                row.competencia,
                f"{Decimal(str(row.valor or 0)):.2f}",
                row.vencimento.isoformat(),
                status,
                atraso,
                row.pago_em.isoformat() if row.pago_em else "",
                f"{Decimal(str(row.valor_pago)):.2f}" if row.valor_pago is not None else "",
            ]
        )
    return "\ufeff" + buf.getvalue()


def _validar_baixa_sem_boleto(
    db: Session,
    row: TituloReceber,
    ator: Atendente,
    motivo: str | None,
) -> str | None:
    """Exige boleto anexado; devolve o motivo quando a exceção auditada é usada (#1387).

    Título sem fatura (implantação/multa) fica fora da regra. A exceção é só para
    quem tem `faturamento.aprovar` — o vínculo ao setor Financeiro não basta.
    """
    if not row.fatura_id:
        return None
    fatura = row.fatura or db.query(Fatura).filter(Fatura.id == row.fatura_id).first()
    if fatura_tem_boleto(fatura):
        return None
    if motivo is None:
        raise HTTPException(status_code=400, detail="Anexe o boleto da fatura antes de dar baixa.")
    # Permissão antes do formato: quem não pode a exceção recebe 403, não 400 por motivo curto.
    if not tem_permissao(ator, "faturamento.aprovar"):
        raise HTTPException(
            status_code=403,
            detail="Sem permissão para dar baixa sem boleto. A exceção exige a permissão faturamento.aprovar.",
        )
    texto = _normalizar_texto_curto(motivo, max_len=SEM_BOLETO_MOTIVO_MAX)
    if texto is None or not (SEM_BOLETO_MOTIVO_MIN <= len(texto) <= SEM_BOLETO_MOTIVO_MAX):
        raise HTTPException(
            status_code=400,
            detail="Descreva o motivo da baixa sem boleto (10 a 500 caracteres).",
        )
    registrar_audit(
        db,
        "faturamento_titulo",
        row.id,
        "baixa_sem_boleto",
        ator.id,
        payload={"motivo": texto, "fatura_id": row.fatura_id},
    )
    return texto


def _compor_observacao_baixa(observacao: str | None, motivo_sem_boleto: str | None) -> str | None:
    texto = _normalizar_texto_curto(observacao, max_len=2000)
    if not motivo_sem_boleto:
        return texto
    prefixada = f"{SEM_BOLETO_PREFIXO} {motivo_sem_boleto}"
    return f"{prefixada} — {texto}" if texto else prefixada


def baixar_titulo(
    db: Session,
    row: TituloReceber,
    ator: Atendente,
    *,
    pago_em: date | None,
    valor_pago: Decimal | None,
    observacao: str | None,
    sem_documento_motivo: str | None = None,
) -> TituloReceber:
    efetivo = status_titulo_efetivo(row)
    if efetivo not in {TITULO_ABERTO, TITULO_VENCIDO}:
        raise HTTPException(status_code=400, detail="Só títulos em aberto ou vencidos podem receber baixa.")
    valor = Decimal(str(valor_pago if valor_pago is not None else row.valor))
    if valor <= 0:
        raise HTTPException(status_code=400, detail="Informe um valor pago maior que zero.")
    motivo_sem_boleto = _validar_baixa_sem_boleto(db, row, ator, sem_documento_motivo)
    row.status = TITULO_PAGO
    row.valor_pago = valor
    row.pago_em = pago_em or _hoje()
    row.baixa_observacao = _compor_observacao_baixa(observacao, motivo_sem_boleto)
    row.baixado_por_id = ator.id
    row.baixado_em = datetime.now(timezone.utc)
    db.flush()
    return row
