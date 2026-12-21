"""API admin — pools Boleto Cloud e vínculos cliente→pool (#1392 / #365)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.api.saas import exigir_saas_control_plane
from app.core.auth import exigir_saas_ops
from app.database import get_db
from app.models.atendente import Atendente
from app.schemas.saas_boleto_cloud import (
    BoletoCloudRead,
    BoletoCloudTestarResultado,
    BoletoCloudUpsert,
    BoletoEmissaoCredencial,
    BoletoLiberacaoConcluir,
    BoletoLiberacaoLista,
    BoletoLiberacaoRead,
    BoletoPoolLista,
    BoletoPoolRead,
    BoletoPoolUpsert,
    BoletoVinculoCreate,
    BoletoVinculoLista,
    BoletoVinculoRead,
)
from app.services import saas_boleto_cloud as svc
from app.services import saas_solicitacao_ingest as ingest

# Prefixo /saas/cobranca: o path antigo /saas/boleto-cloud é bloqueado no navegador
# pelo WAF/Cloudflare (Failed to fetch), enquanto /saas/clientes e afins respondem.
router = APIRouter(prefix="/saas/cobranca", tags=["saas-cobranca"])


def _token_from_headers(authorization: str | None, x_token: str | None) -> str:
    if x_token and x_token.strip():
        return x_token.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


@router.get("/pools", response_model=BoletoPoolLista)
def listar_pools(
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.listar_pools(db)


@router.post("/pools", response_model=BoletoPoolRead, status_code=201)
def criar_pool(
    body: BoletoPoolUpsert,
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.criar_pool(db, body)


@router.get("/pools/{pool_id}", response_model=BoletoPoolRead)
def obter_pool(
    pool_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.pool_para_read(db, svc.obter_pool(db, pool_id))


@router.put("/pools/{pool_id}", response_model=BoletoPoolRead)
def atualizar_pool(
    pool_id: int,
    body: BoletoPoolUpsert,
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.atualizar_pool(db, pool_id, body)


@router.post("/pools/{pool_id}/testar", response_model=BoletoCloudTestarResultado)
def testar_pool(
    pool_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.testar_pool(db, pool_id)


@router.get("/clientes/{cliente_saas_id}/vinculos", response_model=BoletoVinculoLista)
def listar_vinculos(
    cliente_saas_id: int,
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.listar_vinculos_cliente(db, cliente_saas_id)


@router.post(
    "/clientes/{cliente_saas_id}/vinculos",
    response_model=BoletoVinculoRead,
    status_code=201,
)
def criar_vinculo(
    cliente_saas_id: int,
    body: BoletoVinculoCreate,
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.vincular_cliente(db, cliente_saas_id, body)


@router.get("/emissao-credencial", response_model=BoletoEmissaoCredencial)
def emissao_credencial(
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    authorization: str | None = Header(None),
    x_saas_instance_token: str | None = Header(None, alias="X-Saas-Instance-Token"),
):
    """Instância autentica com token de ingest e puxa a API Key do pool (#365)."""
    token = _token_from_headers(authorization, x_saas_instance_token)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Não autorizado")
    cliente = ingest.autenticar_ingest_por_token(db, token)
    return svc.obter_credencial_emissao(db, cliente)


@router.get("/liberacoes", response_model=BoletoLiberacaoLista)
def listar_liberacoes(
    status: str | None = "pendente",
    cliente_saas_id: int | None = None,
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    """Fila Ops: contas bancárias enviadas pelas instâncias para cadastro no BC."""
    return svc.listar_liberacoes(db, status_filtro=status, cliente_saas_id=cliente_saas_id)


@router.post("/liberacoes/{liberacao_id}/concluir", response_model=BoletoLiberacaoRead)
def concluir_liberacao(
    liberacao_id: int,
    body: BoletoLiberacaoConcluir,
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    """Ops cola o token (se preciso), vincula o pool e marca a liberação como pronta."""
    return svc.concluir_liberacao(db, liberacao_id, body)


# --- Compatibilidade piloto ---

@router.get("", response_model=BoletoCloudRead)
def obter(
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.obter_mascarado(db)


@router.put("", response_model=BoletoCloudRead)
def salvar(
    body: BoletoCloudUpsert,
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.upsert(db, body)


@router.post("/testar", response_model=BoletoCloudTestarResultado)
def testar(
    db: Session = Depends(get_db),
    _: None = Depends(exigir_saas_control_plane),
    __: Atendente = Depends(exigir_saas_ops),
):
    return svc.testar_conexao(db)
