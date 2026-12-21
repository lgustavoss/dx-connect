"""Contas bancárias de cobrança na instância do cliente (#1392)."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.models.boleto_pool import (
    LIBERACAO_AGUARDANDO_OPS,
    LIBERACAO_PRONTA,
    LIBERACAO_RASCUNHO,
    CobrancaContaBancaria,
)
from app.models.empresa_sistema import EmpresaSistema
from app.schemas.cobranca_conta import CobrancaContaLista, CobrancaContaRead, CobrancaContaUpsert
from app.services.cobranca.faturamento_cobranca import obter_config_mascarada, resolver_credenciais

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _tem_emissao_pronta(db: Session) -> bool:
    cfg = obter_config_mascarada(db)
    return bool(cfg.get("tem_api_key")) and bool(cfg.get("tem_conta_token"))


def _promover_se_emissao_pronta(db: Session, *, emissao_pronta: bool) -> None:
    if not emissao_pronta:
        return
    agora = _utcnow()
    rows = (
        db.query(CobrancaContaBancaria)
        .filter(
            CobrancaContaBancaria.ativo.is_(True),
            CobrancaContaBancaria.liberacao_status != LIBERACAO_PRONTA,
        )
        .all()
    )
    for row in rows:
        row.liberacao_status = LIBERACAO_PRONTA
        if row.liberacao_pronta_em is None:
            row.liberacao_pronta_em = agora
    if rows:
        db.flush()


def _to_read(row: CobrancaContaBancaria, *, emissao_pronta: bool) -> CobrancaContaRead:
    status = (row.liberacao_status or LIBERACAO_RASCUNHO).strip() or LIBERACAO_RASCUNHO
    if emissao_pronta:
        status = LIBERACAO_PRONTA
    return CobrancaContaRead(
        id=row.id,
        apelido=row.apelido,
        banco_codigo=row.banco_codigo,
        banco_nome=row.banco_nome,
        agencia=row.agencia,
        agencia_dv=row.agencia_dv,
        conta=row.conta,
        conta_dv=row.conta_dv,
        carteira=row.carteira,
        sequencial_nosso_numero=row.sequencial_nosso_numero,
        titular_nome=row.titular_nome,
        titular_documento=row.titular_documento,
        ativo=bool(row.ativo),
        padrao=bool(row.padrao),
        tem_token=bool((row.boleto_cloud_token_cifrado or "").strip()),
        liberacao_status=status,  # type: ignore[arg-type]
        liberacao_solicitada_em=row.liberacao_solicitada_em,
        liberacao_pronta_em=row.liberacao_pronta_em,
        emissao_pronta=emissao_pronta and bool(row.ativo),
        notas=row.notas,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def listar(db: Session) -> CobrancaContaLista:
    emissao_pronta = _tem_emissao_pronta(db)
    _promover_se_emissao_pronta(db, emissao_pronta=emissao_pronta)
    if emissao_pronta:
        db.commit()
    rows = (
        db.query(CobrancaContaBancaria)
        .order_by(
            CobrancaContaBancaria.padrao.desc(),
            CobrancaContaBancaria.apelido.asc(),
            CobrancaContaBancaria.id.asc(),
        )
        .all()
    )
    return CobrancaContaLista(
        items=[_to_read(r, emissao_pronta=emissao_pronta) for r in rows],
        total=len(rows),
        emissao_pronta=emissao_pronta,
    )


def obter(db: Session, conta_id: int) -> CobrancaContaBancaria:
    row = db.query(CobrancaContaBancaria).filter(CobrancaContaBancaria.id == conta_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Conta bancária não encontrada.")
    return row


def _aplicar(row: CobrancaContaBancaria, data: CobrancaContaUpsert) -> None:
    apelido = (data.apelido or "").strip()
    if not apelido:
        raise HTTPException(status_code=400, detail="Informe o apelido da conta.")
    row.apelido = apelido
    row.banco_codigo = (data.banco_codigo or "").strip() or None
    row.banco_nome = (data.banco_nome or "").strip() or None
    row.agencia = (data.agencia or "").strip() or None
    row.agencia_dv = (data.agencia_dv or "").strip() or None
    row.conta = (data.conta or "").strip() or None
    row.conta_dv = (data.conta_dv or "").strip() or None
    row.carteira = (data.carteira or "").strip() or None
    row.sequencial_nosso_numero = (data.sequencial_nosso_numero or "").strip() or None
    # Cedente (titular/CNPJ) vem de empresa_sistema; token de emissão vem do pool Ops.
    # Campos legado no upsert são ignorados de propósito.
    row.ativo = data.ativo
    row.padrao = data.padrao
    row.notas = (data.notas or "").strip() or None
    # Edição dos dados bancários volta ao rascunho se ainda não estiver pronta via token.
    if (row.liberacao_status or "") == LIBERACAO_AGUARDANDO_OPS:
        # Mantém aguardando — reenvio atualiza o snapshot na solicitação.
        pass
    elif (row.liberacao_status or "") != LIBERACAO_PRONTA:
        row.liberacao_status = LIBERACAO_RASCUNHO


def _garantir_unico_padrao(db: Session, row: CobrancaContaBancaria) -> None:
    if not row.padrao:
        return
    (
        db.query(CobrancaContaBancaria)
        .filter(CobrancaContaBancaria.id != row.id, CobrancaContaBancaria.padrao.is_(True))
        .update({"padrao": False}, synchronize_session=False)
    )


def criar(db: Session, data: CobrancaContaUpsert) -> CobrancaContaRead:
    row = CobrancaContaBancaria(liberacao_status=LIBERACAO_RASCUNHO)
    _aplicar(row, data)
    db.add(row)
    db.flush()
    _garantir_unico_padrao(db, row)
    db.commit()
    db.refresh(row)
    return _to_read(row, emissao_pronta=_tem_emissao_pronta(db))


def atualizar(db: Session, conta_id: int, data: CobrancaContaUpsert) -> CobrancaContaRead:
    row = obter(db, conta_id)
    _aplicar(row, data)
    _garantir_unico_padrao(db, row)
    db.commit()
    db.refresh(row)
    return _to_read(row, emissao_pronta=_tem_emissao_pronta(db))


def desativar(db: Session, conta_id: int) -> CobrancaContaRead:
    row = obter(db, conta_id)
    row.ativo = False
    row.padrao = False
    db.commit()
    db.refresh(row)
    return _to_read(row, emissao_pronta=_tem_emissao_pronta(db))


def _validar_para_liberacao(row: CobrancaContaBancaria) -> None:
    faltando: list[str] = []
    if not (row.banco_codigo or row.banco_nome):
        faltando.append("banco")
    if not (row.agencia or "").strip():
        faltando.append("agência")
    if not (row.conta or "").strip():
        faltando.append("conta")
    if not (row.carteira or "").strip():
        faltando.append("carteira")
    if faltando:
        raise HTTPException(
            status_code=400,
            detail=f"Complete os dados bancários antes de solicitar a liberação: {', '.join(faltando)}.",
        )


def _snapshot_conta(db: Session, row: CobrancaContaBancaria) -> dict[str, Any]:
    emp = db.query(EmpresaSistema).order_by(EmpresaSistema.id.asc()).first()
    return {
        "conta_id": row.id,
        "apelido": row.apelido,
        "banco_codigo": row.banco_codigo,
        "banco_nome": row.banco_nome,
        "agencia": row.agencia,
        "agencia_dv": row.agencia_dv,
        "conta": row.conta,
        "conta_dv": row.conta_dv,
        "carteira": row.carteira,
        "sequencial_nosso_numero": row.sequencial_nosso_numero,
        "notas": row.notas,
        "cedente_razao_social": (emp.razao_social if emp else None) or (emp.nome if emp else None),
        "cedente_cnpj": emp.cnpj if emp else None,
    }


def _ingest_liberacao_url() -> str | None:
    base = (settings.SAAS_CONTROL_PLANE_INGEST_URL or "").strip().rstrip("/")
    if base:
        # Aceita URL completa de solicitacoes ou só o host /v1/saas
        if base.endswith("/ingest/solicitacoes"):
            return base[: -len("/ingest/solicitacoes")] + "/ingest/cobranca-liberacao"
        if "/v1/saas" in base:
            parsed = urlparse(base)
            root = f"{parsed.scheme}://{parsed.netloc}"
            return f"{root}/v1/saas/ingest/cobranca-liberacao"
        return f"{base}/ingest/cobranca-liberacao"
    loopback = (settings.SAAS_INGEST_LOOPBACK_URL or "").strip()
    if loopback:
        if loopback.rstrip("/").endswith("/ingest/solicitacoes"):
            return loopback.rstrip("/")[: -len("/ingest/solicitacoes")] + "/ingest/cobranca-liberacao"
        return loopback.rstrip("/") + "/ingest/cobranca-liberacao"
    return None


def _notificar_ops(db: Session, row: CobrancaContaBancaria, snapshot: dict[str, Any]) -> None:
    """Envia snapshot ao control-plane (ingest) ou grava localmente se este processo é o Ops."""
    from app.services import saas_boleto_cloud as saas_bc
    from app.services import saas_solicitacao_ingest as ingest

    if settings.SAAS_CONTROL_PLANE:
        slug = ingest.instance_slug_local()
        from app.models.cliente_saas import ClienteSaaS

        cliente = db.query(ClienteSaaS).filter(ClienteSaaS.slug == slug).first()
        if cliente is None:
            # Dev local: usa o primeiro cliente se o slug da instância não bater.
            cliente = db.query(ClienteSaaS).order_by(ClienteSaaS.id.asc()).first()
        if cliente is not None:
            saas_bc.upsert_liberacao_solicitacao(
                db,
                cliente=cliente,
                conta_id_origem=row.id,
                snapshot=snapshot,
            )
            return

    url = _ingest_liberacao_url()
    token = (settings.SAAS_INSTANCE_INGEST_TOKEN or "").strip()
    if not url or not token:
        logger.info(
            "liberacao_conta_sem_ingest: status local atualizado; Ops não notificado "
            "(configure SAAS_CONTROL_PLANE_INGEST_URL e SAAS_INSTANCE_INGEST_TOKEN)."
        )
        return

    slug = ingest.instance_slug_local()
    try:
        resp = httpx.post(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            json={
                "conta_id_origem": row.id,
                "snapshot": snapshot,
                "instance_slug": slug,
            },
            timeout=20.0,
        )
        if resp.status_code >= 400:
            logger.warning(
                "liberacao_conta_ingest_http=%s body=%s",
                resp.status_code,
                (resp.text or "")[:300],
            )
    except httpx.HTTPError as e:
        logger.warning("liberacao_conta_ingest_rede: %s", type(e).__name__)


def solicitar_liberacao(db: Session, conta_id: int) -> CobrancaContaRead:
    row = obter(db, conta_id)
    if not row.ativo:
        raise HTTPException(status_code=400, detail="Reative a conta antes de solicitar a liberação.")
    _validar_para_liberacao(row)
    if _tem_emissao_pronta(db):
        row.liberacao_status = LIBERACAO_PRONTA
        row.liberacao_pronta_em = row.liberacao_pronta_em or _utcnow()
        db.commit()
        db.refresh(row)
        return _to_read(row, emissao_pronta=True)

    snapshot = _snapshot_conta(db, row)
    row.liberacao_status = LIBERACAO_AGUARDANDO_OPS
    row.liberacao_solicitada_em = _utcnow()
    db.flush()
    _notificar_ops(db, row, snapshot)
    db.commit()
    db.refresh(row)
    return _to_read(row, emissao_pronta=False)


def verificar_liberacao(db: Session, conta_id: int) -> CobrancaContaRead:
    """Tenta puxar credenciais do Ops e promove o status se o token já chegou."""
    row = obter(db, conta_id)
    try:
        resolver_credenciais(db)
        db.commit()
    except HTTPException:
        db.rollback()
        row = obter(db, conta_id)

    emissao_pronta = _tem_emissao_pronta(db)
    if emissao_pronta:
        _promover_se_emissao_pronta(db, emissao_pronta=True)
        db.commit()
        db.refresh(row)
    return _to_read(row, emissao_pronta=emissao_pronta)
