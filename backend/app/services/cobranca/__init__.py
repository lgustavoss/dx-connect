"""Cobrança externa — adaptadores de boleto (#365)."""

from app.services.cobranca.boleto_emissao import (
    ResultadoGeracaoBoleto,
    cancelar_boleto_titulo,
    gerar_boleto_titulo,
)
from app.services.cobranca.provedor import BoletoEmitido, ProvedorCobranca, get_provedor
from app.services.cobranca.faturamento_cobranca import (
    aplicar_espelho_pool,
    obter_config_mascarada,
    resolver_credenciais,
)

__all__ = [
    "BoletoEmitido",
    "ProvedorCobranca",
    "ResultadoGeracaoBoleto",
    "aplicar_espelho_pool",
    "cancelar_boleto_titulo",
    "gerar_boleto_titulo",
    "get_provedor",
    "obter_config_mascarada",
    "resolver_credenciais",
]
