"""API — status do provedor de cobrança na instância (#365)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.audit import registrar_audit
from app.core.auth import exigir_faturamento, exigir_permissao
from app.database import get_db
from app.models.atendente import Atendente
from app.schemas.cobranca_provedor import CobrancaProvedorEspelhoIn, CobrancaProvedorRead
from app.services.cobranca.faturamento_cobranca import (
    aplicar_espelho_pool,
    obter_config_mascarada,
)

router = APIRouter(prefix="/cobranca/provedor", tags=["cobranca-provedor"])


@router.get("", response_model=CobrancaProvedorRead)
def status_provedor(
    db: Session = Depends(get_db),
    _: Atendente = Depends(exigir_faturamento("faturamento.ver")),
):
    """Status mascarado — sem expor a API Key."""
    return CobrancaProvedorRead(**obter_config_mascarada(db))


@router.post("/espelho", response_model=CobrancaProvedorRead)
def gravar_espelho(
    body: CobrancaProvedorEspelhoIn,
    db: Session = Depends(get_db),
    atendente: Atendente = Depends(exigir_permissao("faturamento.politica")),
):
    """Grava/atualiza o espelho local da API Key (admin financeiro)."""
    row = aplicar_espelho_pool(
        db,
        api_key=body.api_key,
        api_base_url=body.api_base_url,
        pool_id=body.pool_id,
        pool_apelido=body.pool_apelido,
        conta_token=body.conta_token,
    )
    registrar_audit(
        db,
        "faturamento_cobranca",
        row.id,
        "update",
        atendente.id,
        payload={
            "pool_id_origem": row.pool_id_origem,
            "pool_apelido": row.pool_apelido,
            "tem_api_key": True,
            "tem_conta_token": bool((body.conta_token or "").strip())
            or bool((row.conta_token_cifrado or "").strip()),
        },
    )
    db.commit()
    return CobrancaProvedorRead(**obter_config_mascarada(db))
