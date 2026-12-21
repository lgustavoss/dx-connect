"""Adaptador Boleto Cloud (#365 / #362)."""

from __future__ import annotations

import base64
import logging
import re
from decimal import Decimal
from urllib.parse import urljoin

import httpx

from app.models.faturamento import BOLETO_CLOUD_URL_SANDBOX
from app.services.cobranca.provedor import BoletoEmitido, PedidoBoleto

logger = logging.getLogger(__name__)


class BoletoCloudErro(Exception):
    def __init__(self, mensagem: str, *, http_status: int | None = None):
        super().__init__(mensagem)
        self.http_status = http_status
        self.mensagem = mensagem


def _so_digitos(valor: str | None) -> str:
    return re.sub(r"\D+", "", valor or "")


def _auth_header(api_key: str) -> dict[str, str]:
    cred = base64.b64encode(f"{api_key}:token".encode("utf-8")).decode("ascii")
    return {
        "Authorization": f"Basic {cred}",
        "Accept": "application/json",
    }


def _valor_bc(valor: Decimal) -> str:
    # Boleto Cloud espera valor com 2 casas, ponto decimal.
    return f"{Decimal(valor).quantize(Decimal('0.01')):.2f}"


class BoletoCloudProvedor:
    def __init__(self, *, api_key: str, api_base_url: str, client: httpx.Client | None = None):
        self.api_key = (api_key or "").strip()
        if not self.api_key:
            raise BoletoCloudErro("API Key do Boleto Cloud ausente.")
        self.base = (api_base_url or BOLETO_CLOUD_URL_SANDBOX).rstrip("/") + "/"
        self._client = client
        self._own_client = client is None

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=40.0)
        return self._client

    def close(self) -> None:
        if self._own_client and self._client is not None:
            self._client.close()
            self._client = None

    def _form_boleto(self, pedido: PedidoBoleto) -> dict[str, str]:
        pag = pedido.pagador
        doc = _so_digitos(pag.documento)
        data: dict[str, str] = {
            "boleto.conta.token": pedido.conta_token,
            "boleto.emissao": pedido.emissao.isoformat(),
            "boleto.vencimento": pedido.vencimento.isoformat(),
            "boleto.documento": pedido.numero_documento[:20],
            "boleto.numero": pedido.numero_documento[:20],
            "boleto.titulo": (pedido.titulo or "Cobrança")[:200],
            "boleto.valor": _valor_bc(pedido.valor),
            "boleto.pagador.nome": (pag.nome or "Pagador")[:200],
            "boleto.pagador.cprf": doc,
            "boleto.tokenControleUsuario": pedido.token_controle[:80],
        }
        if pedido.instrucao:
            data["boleto.instrucao"] = pedido.instrucao[:500]
        if pedido.multa_percentual is not None:
            data["boleto.multa"] = f"{Decimal(pedido.multa_percentual).quantize(Decimal('0.01')):.2f}"
        if pedido.juros_diario_percentual is not None:
            data["boleto.juros"] = f"{Decimal(pedido.juros_diario_percentual).quantize(Decimal('0.0001')):.4f}"
        if pedido.desconto_percentual is not None:
            pct = f"{Decimal(pedido.desconto_percentual).quantize(Decimal('0.01')):.2f}"
            dias = pedido.desconto_dias_antes
            if dias is None or int(dias) == 0:
                data["boleto.desconto"] = pct
            else:
                data["boleto.descontoDetalhe.percentual"] = pct
                data["boleto.descontoDetalhe.dias"] = str(int(dias))
        if pag.cep:
            data["boleto.pagador.endereco.cep"] = _so_digitos(pag.cep)[:8]
        if pag.uf:
            data["boleto.pagador.endereco.uf"] = pag.uf[:2].upper()
        if pag.cidade:
            data["boleto.pagador.endereco.localidade"] = pag.cidade[:100]
        if pag.bairro:
            data["boleto.pagador.endereco.bairro"] = pag.bairro[:100]
        if pag.endereco:
            data["boleto.pagador.endereco.logradouro"] = pag.endereco[:200]
        if pag.numero:
            data["boleto.pagador.endereco.numero"] = pag.numero[:20]
        if pag.complemento:
            data["boleto.pagador.endereco.complemento"] = pag.complemento[:100]
        return data

    def emitir(self, pedido: PedidoBoleto) -> BoletoEmitido:
        url = urljoin(self.base, "boletos")
        headers = {
            **_auth_header(self.api_key),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        try:
            resp = self._http().post(url, headers=headers, data=self._form_boleto(pedido))
        except httpx.HTTPError as e:
            logger.info("boleto_cloud_emitir_rede: %s", type(e).__name__)
            raise BoletoCloudErro("Não foi possível alcançar o Boleto Cloud.") from e

        if resp.status_code in (401, 403):
            raise BoletoCloudErro("API Key recusada pelo Boleto Cloud.", http_status=resp.status_code)
        if resp.status_code >= 400:
            detalhe = (resp.text or "")[:400]
            raise BoletoCloudErro(
                f"Boleto Cloud recusou a emissão (HTTP {resp.status_code}). {detalhe}".strip(),
                http_status=resp.status_code,
            )

        token = (
            resp.headers.get("X-BoletoCloud-Token")
            or resp.headers.get("X-Boleto-Token")
            or ""
        ).strip()
        body: dict = {}
        try:
            parsed = resp.json()
            if isinstance(parsed, dict):
                body = parsed
        except Exception:
            body = {}

        if not token:
            token = str(
                body.get("token")
                or body.get("boletoToken")
                or (body.get("boleto") or {}).get("token")
                or ""
            ).strip()
        if not token:
            raise BoletoCloudErro("Boleto Cloud não devolveu o token do boleto.")

        boleto = body.get("boleto") if isinstance(body.get("boleto"), dict) else body
        linha = (
            boleto.get("linhaDigitavel")
            or boleto.get("linha_digitavel")
            or body.get("linhaDigitavel")
        )
        barras = boleto.get("codigoBarras") or boleto.get("codigo_barras") or body.get("codigoBarras")
        pix = (
            boleto.get("pixCopiaECola")
            or boleto.get("pix_copia_cola")
            or body.get("pixCopiaECola")
        )
        status = boleto.get("situacao") or boleto.get("status") or body.get("situacao") or "emitido"

        pdf: bytes | None = None
        try:
            pdf = self.baixar_pdf(token)
        except BoletoCloudErro:
            logger.info("boleto_cloud_pdf_apos_emissao_falhou token=%s", token[:8])

        return BoletoEmitido(
            token=token,
            linha_digitavel=str(linha).strip() if linha else None,
            codigo_barras=str(barras).strip() if barras else None,
            pix_copia_cola=str(pix).strip() if pix else None,
            status=str(status).strip() if status else None,
            pdf_bytes=pdf,
        )

    def baixar_pdf(self, token: str) -> bytes:
        url = urljoin(self.base, f"boletos/{token}")
        headers = {
            **_auth_header(self.api_key),
            "Accept": "application/pdf",
        }
        try:
            resp = self._http().get(url, headers=headers)
        except httpx.HTTPError as e:
            raise BoletoCloudErro("Falha de rede ao baixar o PDF do boleto.") from e
        if resp.status_code >= 400:
            raise BoletoCloudErro(
                f"Não foi possível baixar o PDF (HTTP {resp.status_code}).",
                http_status=resp.status_code,
            )
        data = resp.content or b""
        if not data:
            raise BoletoCloudErro("PDF do boleto veio vazio.")
        return data

    def cancelar(self, token: str) -> None:
        url = urljoin(self.base, f"boletos/{token}/baixa")
        headers = {
            **_auth_header(self.api_key),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        try:
            resp = self._http().put(url, headers=headers, data={"boleto.baixa.tipo": "CANCELAMENTO"})
        except httpx.HTTPError as e:
            raise BoletoCloudErro("Falha de rede ao cancelar o boleto.") from e
        if resp.status_code in (401, 403):
            raise BoletoCloudErro("API Key recusada ao cancelar o boleto.", http_status=resp.status_code)
        if resp.status_code >= 400 and resp.status_code != 404:
            raise BoletoCloudErro(
                f"Não foi possível cancelar o boleto (HTTP {resp.status_code}).",
                http_status=resp.status_code,
            )
