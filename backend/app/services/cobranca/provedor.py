"""Protocolo ProvedorCobranca e tipos compartilhados (#365)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class PagadorBoleto:
    nome: str
    documento: str  # CPF/CNPJ só dígitos ou formatado
    cep: str | None = None
    uf: str | None = None
    cidade: str | None = None
    bairro: str | None = None
    endereco: str | None = None
    numero: str | None = None
    complemento: str | None = None


@dataclass(frozen=True)
class PedidoBoleto:
    token_controle: str
    valor: Decimal
    vencimento: date
    emissao: date
    titulo: str
    numero_documento: str
    pagador: PagadorBoleto
    conta_token: str
    instrucao: str | None = None
    # Multa %; juros diário % (já convertido); desconto % e prazo em dias antes do vencimento.
    multa_percentual: Decimal | None = None
    juros_diario_percentual: Decimal | None = None
    desconto_percentual: Decimal | None = None
    desconto_dias_antes: int | None = None


@dataclass(frozen=True)
class BoletoEmitido:
    token: str
    linha_digitavel: str | None
    codigo_barras: str | None
    pix_copia_cola: str | None
    status: str | None
    pdf_bytes: bytes | None = None


class ProvedorCobranca(Protocol):
    def emitir(self, pedido: PedidoBoleto) -> BoletoEmitido: ...

    def baixar_pdf(self, token: str) -> bytes: ...

    def cancelar(self, token: str) -> None: ...


def get_provedor(*, api_key: str, api_base_url: str, client=None) -> ProvedorCobranca:
    from app.services.cobranca.boleto_cloud import BoletoCloudProvedor

    return BoletoCloudProvedor(api_key=api_key, api_base_url=api_base_url, client=client)
