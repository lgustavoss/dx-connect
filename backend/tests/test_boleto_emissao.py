"""Emissão de boleto via adaptador fakeado (#365) — sem rede no CI."""

from __future__ import annotations

from datetime import date

from app.database import SessionLocal
from app.models.boleto_pool import CobrancaContaBancaria
from app.models.faturamento import FaturamentoCobranca, TituloReceber
from app.services.cobranca.boleto_cloud import BoletoCloudErro
from app.services.cobranca.provedor import BoletoEmitido, PedidoBoleto
from app.services.secret_box import encrypt_str
from tests.test_implantacao import _assinar_contrato


class _FakeProvedor:
    def __init__(self, *, falhar: bool = False, token: str = "tok-fake-001"):
        self.falhar = falhar
        self.token = token
        self.emitidos: list[PedidoBoleto] = []
        self.cancelados: list[str] = []

    def emitir(self, pedido: PedidoBoleto) -> BoletoEmitido:
        self.emitidos.append(pedido)
        if self.falhar:
            raise BoletoCloudErro("Simulado: provedor recusou.")
        return BoletoEmitido(
            token=self.token,
            linha_digitavel="23793.38128 60000.000003 00000.000400 1 84340000010000",
            codigo_barras="23791843400000100003381286000000000000000000",
            pix_copia_cola="00020126BR.GOV.BCB.PIX0136fake",
            status="emitido",
            pdf_bytes=b"%PDF-1.4 fake-boleto",
        )

    def baixar_pdf(self, token: str) -> bytes:
        return b"%PDF-1.4 fake-boleto"

    def cancelar(self, token: str) -> None:
        self.cancelados.append(token)


def _preparar_cobranca(db) -> None:
    db.add(
        CobrancaContaBancaria(
            apelido="Conta teste",
            boleto_cloud_token_cifrado=encrypt_str("conta-token-teste"),
            ativo=True,
            padrao=True,
        )
    )
    db.add(
        FaturamentoCobranca(
            provedor="boleto_cloud",
            api_base_url="https://sandbox.boletocloud.com/api/v1",
            api_key_cifrada=encrypt_str("api-key-teste"),
            ativo=True,
            pool_apelido="pool-teste",
        )
    )
    db.commit()


def _fatura_aprovada_com_titulo(client, auth_headers) -> tuple[int, int]:
    h_com = auth_headers["comercial"]
    h_fin = auth_headers["a2"]
    h_admin = auth_headers["admin"]
    contrato = _assinar_contrato(client, h_com)
    cid = contrato["id"]
    empresa_id = contrato["empresa_id"]
    inicio = date.fromisoformat(str(contrato["data_inicio"]))
    comp = f"{inicio.year:04d}-{inicio.month:02d}"

    client.patch(
        f"/v1/empresas/{empresa_id}",
        headers=h_admin,
        json={"emite_nfse": False},
    )
    g = client.post(
        "/v1/faturamento/faturas",
        headers=h_fin,
        json={"contrato_id": cid, "competencia": comp},
    )
    assert g.status_code == 201, g.text
    fid = g.json()["id"]
    ap = client.post(f"/v1/faturamento/faturas/{fid}/aprovar", headers=h_fin)
    assert ap.status_code == 200, ap.text
    titulo = ap.json().get("titulo") or {}
    assert titulo.get("id"), ap.text
    return fid, titulo["id"]


def test_gerar_boleto_sucesso_idempotente_e_pdf(client, auth_headers, monkeypatch):
    from app.services.cobranca import boleto_emissao as em

    db = SessionLocal()
    try:
        _preparar_cobranca(db)
    finally:
        db.close()

    fake = _FakeProvedor()
    monkeypatch.setattr(em, "get_provedor", lambda **kwargs: fake)

    fid, tid = _fatura_aprovada_com_titulo(client, auth_headers)
    h = auth_headers["a2"]

    r1 = client.post(f"/v1/faturamento/titulos/{tid}/gerar-boleto", headers=h)
    assert r1.status_code == 200, r1.text
    body = r1.json()
    assert body["boleto_gerado"] is True
    assert "boleto_token" not in body  # token só no banco / auditoria
    assert body["boleto_linha_digitavel"]
    assert body["boleto_codigo_barras"]
    assert body["boleto_pix_copia_cola"]
    assert body["boleto_status"] == "emitido"
    assert body["tem_boleto"] is True
    assert len(fake.emitidos) == 1
    assert fake.emitidos[0].token_controle == f"desk-titulo-{tid}"

    db = SessionLocal()
    try:
        row = db.query(TituloReceber).filter(TituloReceber.id == tid).one()
        assert row.boleto_token == "tok-fake-001"
    finally:
        db.close()

    fat = client.get(f"/v1/faturamento/faturas/{fid}", headers=h)
    assert fat.status_code == 200
    anexos = fat.json().get("anexos") or []
    assert any(a["tipo"] == "boleto" for a in anexos)

    r2 = client.post(f"/v1/faturamento/titulos/{tid}/gerar-boleto", headers=h)
    assert r2.status_code == 200, r2.text
    assert r2.json()["boleto_gerado"] is True
    assert len(fake.emitidos) == 1  # idempotente


def test_gerar_boleto_erro_grava_ultimo_erro(client, auth_headers, monkeypatch):
    from app.models.audit_log import AuditLog
    from app.services.cobranca import boleto_emissao as em

    db = SessionLocal()
    try:
        _preparar_cobranca(db)
    finally:
        db.close()

    fake = _FakeProvedor(falhar=True)
    monkeypatch.setattr(em, "get_provedor", lambda **kwargs: fake)

    _, tid = _fatura_aprovada_com_titulo(client, auth_headers)
    h = auth_headers["a2"]

    r = client.post(f"/v1/faturamento/titulos/{tid}/gerar-boleto", headers=h)
    assert r.status_code == 502, r.text
    assert "recusou" in (r.json().get("detail") or "").lower() or "Simulado" in (
        r.json().get("detail") or ""
    )

    db = SessionLocal()
    try:
        row = db.query(TituloReceber).filter(TituloReceber.id == tid).one()
        assert row.boleto_status == "erro"
        assert row.boleto_ultimo_erro
        assert row.boleto_token is None
        audits = (
            db.query(AuditLog)
            .filter(AuditLog.entity_type == "faturamento_titulo", AuditLog.entity_id == tid)
            .all()
        )
        assert any(
            (a.payload_json or {}).get("acao") == "gerar_boleto_erro" for a in audits
        ), [a.payload_json for a in audits]
    finally:
        db.close()


def test_cancelar_titulo_baixa_boleto_no_provedor(client, auth_headers, monkeypatch):
    from app.services.cobranca import boleto_emissao as em

    db = SessionLocal()
    try:
        _preparar_cobranca(db)
    finally:
        db.close()

    fake = _FakeProvedor()
    monkeypatch.setattr(em, "get_provedor", lambda **kwargs: fake)

    _, tid = _fatura_aprovada_com_titulo(client, auth_headers)
    h = auth_headers["a2"]

    assert client.post(f"/v1/faturamento/titulos/{tid}/gerar-boleto", headers=h).status_code == 200
    cancel = client.post(
        f"/v1/faturamento/titulos/{tid}/cancelar",
        headers=h,
        json={"motivo": "cliente desistiu"},
    )
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["status"] == "cancelado"
    assert fake.cancelados == ["tok-fake-001"]


def test_gerar_boleto_exige_conta_e_rbac(client, auth_headers, monkeypatch):
    from app.services.cobranca import boleto_emissao as em

    fake = _FakeProvedor()
    monkeypatch.setattr(em, "get_provedor", lambda **kwargs: fake)

    _, tid = _fatura_aprovada_com_titulo(client, auth_headers)
    # Sem conta bancária / API Key → 400
    r = client.post(
        f"/v1/faturamento/titulos/{tid}/gerar-boleto",
        headers=auth_headers["a2"],
    )
    assert r.status_code == 400, r.text

    # Atendente sem faturamento.gerar
    assert (
        client.post(
            f"/v1/faturamento/titulos/{tid}/gerar-boleto",
            headers=auth_headers["a1"],
        ).status_code
        == 403
    )


def test_provedor_status_mascarado(client, auth_headers):
    db = SessionLocal()
    try:
        _preparar_cobranca(db)
    finally:
        db.close()

    r = client.get("/v1/cobranca/provedor", headers=auth_headers["a2"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tem_api_key"] is True
    assert "api_key" not in body
    assert body["pool_apelido"] == "pool-teste"
