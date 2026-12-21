"""Config de cobrança na instância — espelho da API Key e token do pool (#365)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import settings
from app.models.faturamento import (
    BOLETO_CLOUD_URL_SANDBOX,
    PROVEDOR_BOLETO_CLOUD,
    FaturamentoCobranca,
)
from app.services.secret_box import decrypt_str, encrypt_str

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CredenciaisCobranca:
    api_key: str
    api_base_url: str
    provedor: str
    pool_apelido: str | None = None
    conta_token: str | None = None


def garantir_config(db: Session) -> FaturamentoCobranca:
    row = db.query(FaturamentoCobranca).order_by(FaturamentoCobranca.id.asc()).first()
    if row:
        return row
    row = FaturamentoCobranca(
        provedor=PROVEDOR_BOLETO_CLOUD,
        api_base_url=BOLETO_CLOUD_URL_SANDBOX,
        ativo=True,
    )
    db.add(row)
    db.flush()
    return row


def obter_config_mascarada(db: Session) -> dict:
    row = garantir_config(db)
    return {
        "provedor": row.provedor,
        "api_base_url": row.api_base_url or BOLETO_CLOUD_URL_SANDBOX,
        "ativo": bool(row.ativo),
        "tem_api_key": bool((row.api_key_cifrada or "").strip()),
        "tem_conta_token": bool((row.conta_token_cifrado or "").strip()),
        "pool_id_origem": row.pool_id_origem,
        "pool_apelido": row.pool_apelido,
    }


def aplicar_espelho_pool(
    db: Session,
    *,
    api_key: str,
    api_base_url: str,
    pool_id: int | None = None,
    pool_apelido: str | None = None,
    provedor: str = PROVEDOR_BOLETO_CLOUD,
    conta_token: str | None = None,
) -> FaturamentoCobranca:
    key = (api_key or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="API Key vazia — não foi possível espelhar.")
    base = (api_base_url or BOLETO_CLOUD_URL_SANDBOX).strip().rstrip("/")
    if not base.startswith("https://"):
        raise HTTPException(status_code=400, detail="URL base do provedor inválida.")
    row = garantir_config(db)
    row.provedor = (provedor or PROVEDOR_BOLETO_CLOUD).strip() or PROVEDOR_BOLETO_CLOUD
    row.api_base_url = base
    row.api_key_cifrada = encrypt_str(key)
    token = (conta_token or "").strip()
    if token:
        row.conta_token_cifrado = encrypt_str(token)
    row.pool_id_origem = pool_id
    row.pool_apelido = (pool_apelido or "").strip() or None
    row.ativo = True
    db.flush()
    return row


def _puxar_do_control_plane() -> CredenciaisCobranca | None:
    """Fallback: instância puxa a key do Ops com o token de ingest."""
    url = (settings.SAAS_CONTROL_PLANE_INGEST_URL or "").strip().rstrip("/")
    token = (settings.SAAS_INSTANCE_INGEST_TOKEN or "").strip()
    if not url or not token:
        return None
    endpoint = f"{url}/v1/saas/cobranca/emissao-credencial"
    try:
        resp = httpx.get(
            endpoint,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=20.0,
        )
    except httpx.HTTPError as e:
        logger.info("cobranca_pull_credencial_rede: %s", type(e).__name__)
        return None
    if resp.status_code >= 400:
        logger.info("cobranca_pull_credencial_http=%s", resp.status_code)
        return None
    try:
        body = resp.json()
    except Exception:
        return None
    api_key = (body.get("api_key") or "").strip()
    if not api_key:
        return None
    return CredenciaisCobranca(
        api_key=api_key,
        api_base_url=(body.get("api_base_url") or BOLETO_CLOUD_URL_SANDBOX).strip(),
        provedor=(body.get("provedor") or PROVEDOR_BOLETO_CLOUD).strip(),
        pool_apelido=(body.get("pool_apelido") or None),
        conta_token=(body.get("conta_token") or None) or None,
    )


def resolver_credenciais(db: Session) -> CredenciaisCobranca:
    row = garantir_config(db)
    if not row.ativo:
        raise HTTPException(
            status_code=400,
            detail="Cobrança por boleto está inativa nesta instância.",
        )
    if (row.api_key_cifrada or "").strip():
        try:
            api_key = decrypt_str(row.api_key_cifrada)
        except ValueError as e:
            raise HTTPException(
                status_code=500,
                detail="Não foi possível ler a API Key cifrada da cobrança.",
            ) from e
        conta_token = None
        if (row.conta_token_cifrado or "").strip():
            try:
                conta_token = decrypt_str(row.conta_token_cifrado)
            except ValueError as e:
                raise HTTPException(
                    status_code=500,
                    detail="Não foi possível ler o token de emissão cifrado.",
                ) from e
        return CredenciaisCobranca(
            api_key=api_key,
            api_base_url=row.api_base_url or BOLETO_CLOUD_URL_SANDBOX,
            provedor=row.provedor or PROVEDOR_BOLETO_CLOUD,
            pool_apelido=row.pool_apelido,
            conta_token=conta_token,
        )

    puxada = _puxar_do_control_plane()
    if puxada:
        aplicar_espelho_pool(
            db,
            api_key=puxada.api_key,
            api_base_url=puxada.api_base_url,
            pool_apelido=puxada.pool_apelido,
            provedor=puxada.provedor,
            conta_token=puxada.conta_token,
        )
        return puxada

    raise HTTPException(
        status_code=400,
        detail=(
            "Credenciais de emissão ainda não chegaram a esta instância. "
            "Vincule o cliente a um pool no painel Ops (Cobrança) e aguarde o espelho."
        ),
    )
