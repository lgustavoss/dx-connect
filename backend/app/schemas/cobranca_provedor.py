"""Schemas — status do provedor de cobrança na instância (#365)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CobrancaProvedorRead(BaseModel):
    provedor: str
    api_base_url: str
    ativo: bool
    tem_api_key: bool
    tem_conta_token: bool = False
    pool_id_origem: int | None = None
    pool_apelido: str | None = None


class CobrancaProvedorEspelhoIn(BaseModel):
    """Grava espelho local da API Key e token (uso interno / testes; preferir pull)."""

    api_key: str = Field(..., min_length=8, max_length=512)
    api_base_url: str = Field(
        default="https://sandbox.boletocloud.com/api/v1",
        min_length=8,
        max_length=255,
    )
    pool_id: int | None = None
    pool_apelido: str | None = Field(default=None, max_length=120)
    conta_token: str | None = Field(default=None, max_length=512)
