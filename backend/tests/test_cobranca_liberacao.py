"""UX operacional: solicitar liberação → fila Ops → concluir (#Ops-centric BC)."""

from __future__ import annotations

from datetime import date

from app.models.boleto_pool import (
    LIBERACAO_AGUARDANDO_OPS,
    LIBERACAO_PRONTA,
    SOLICITACAO_CONCLUIDA,
    SOLICITACAO_PENDENTE,
    BoletoLiberacaoSolicitacao,
    BoletoPool,
    CobrancaContaBancaria,
)
from app.models.cliente_saas import ClienteSaaS
from app.models.faturamento import FaturamentoCobranca
from app.services.secret_box import encrypt_str


def _limpar_emissao(db_session):
    row = db_session.query(FaturamentoCobranca).order_by(FaturamentoCobranca.id.asc()).first()
    if row:
        row.api_key_cifrada = None
        row.conta_token_cifrado = None
        row.pool_id_origem = None
        row.pool_apelido = None
        db_session.commit()


def test_solicitar_liberacao_cria_fila_ops(client, auth_headers, db_session, monkeypatch):
    monkeypatch.setenv("SAAS_CONTROL_PLANE", "true")
    # Garante flag lida se settings já carregou — força via settings se existir.
    from app.config import settings

    monkeypatch.setattr(settings, "SAAS_CONTROL_PLANE", True)

    _limpar_emissao(db_session)

    cli = ClienteSaaS(
        nome="Cliente Liberacao",
        slug="cliente-liberacao",
        status="ativo",
        data_inicio=date(2026, 1, 1),
    )
    db_session.add(cli)
    db_session.commit()

    h = auth_headers["admin"]
    criado = client.post(
        "/v1/cobranca/contas-bancarias",
        headers=h,
        json={
            "apelido": "Conta lib",
            "banco_codigo": "341",
            "banco_nome": "Itaú",
            "agencia": "1234",
            "conta": "56789",
            "conta_dv": "0",
            "carteira": "109",
            "sequencial_nosso_numero": "1",
            "padrao": True,
        },
    )
    assert criado.status_code == 201, criado.text
    cid = criado.json()["id"]
    assert criado.json()["liberacao_status"] == "rascunho"

    # incompleto
    incompleta = client.post(
        "/v1/cobranca/contas-bancarias",
        headers=h,
        json={"apelido": "Incompleta", "agencia": "1"},
    )
    assert incompleta.status_code == 201
    bad = client.post(
        f"/v1/cobranca/contas-bancarias/{incompleta.json()['id']}/solicitar-liberacao",
        headers=h,
    )
    assert bad.status_code == 400

    ok = client.post(f"/v1/cobranca/contas-bancarias/{cid}/solicitar-liberacao", headers=h)
    assert ok.status_code == 200, ok.text
    assert ok.json()["liberacao_status"] == LIBERACAO_AGUARDANDO_OPS

    row = db_session.query(CobrancaContaBancaria).filter(CobrancaContaBancaria.id == cid).one()
    assert row.liberacao_status == LIBERACAO_AGUARDANDO_OPS
    assert row.liberacao_solicitada_em is not None

    sol = (
        db_session.query(BoletoLiberacaoSolicitacao)
        .filter(BoletoLiberacaoSolicitacao.status == SOLICITACAO_PENDENTE)
        .all()
    )
    assert len(sol) >= 1
    snap = sol[-1].snapshot_json or {}
    assert snap.get("agencia") == "1234"
    assert snap.get("carteira") == "109"


def test_ops_concluir_liberacao_espelha_token(client, auth_headers, db_session, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "SAAS_CONTROL_PLANE", True)
    _limpar_emissao(db_session)

    h_ops = auth_headers.get("ops") or auth_headers["admin"]
    # Preferir usuário ops se o fixture tiver.
    login = client.post(
        "/v1/auth/login",
        json={"email": "ops@deskrudder.local", "senha": "ops123456"},
    )
    if login.status_code == 200:
        h_ops = {"Authorization": f"Bearer {login.json()['access_token']}"}

    cli = ClienteSaaS(
        nome="Cliente Concluir",
        slug="cliente-concluir",
        status="ativo",
        data_inicio=date(2026, 1, 1),
    )
    db_session.add(cli)
    db_session.flush()

    pool = BoletoPool(
        apelido="pool-lib",
        api_base_url="https://sandbox.boletocloud.com/api/v1",
        api_key_cifrada=encrypt_str("api-key-lib-teste"),
        ativo=True,
    )
    db_session.add(pool)
    db_session.flush()

    sol = BoletoLiberacaoSolicitacao(
        cliente_saas_id=cli.id,
        conta_id_origem=99,
        status=SOLICITACAO_PENDENTE,
        snapshot_json={
            "apelido": "Conta",
            "banco_codigo": "001",
            "agencia": "1",
            "conta": "2",
            "carteira": "17",
            "cedente_razao_social": "Empresa Teste",
            "cedente_cnpj": "12345678000199",
        },
    )
    db_session.add(sol)
    db_session.commit()

    lista = client.get("/v1/saas/cobranca/liberacoes?status=pendente", headers=h_ops)
    assert lista.status_code == 200, lista.text
    assert any(i["id"] == sol.id for i in lista.json()["items"])

    conc = client.post(
        f"/v1/saas/cobranca/liberacoes/{sol.id}/concluir",
        headers=h_ops,
        json={"pool_id": pool.id, "conta_token": "token-liberacao-ok"},
    )
    assert conc.status_code == 200, conc.text
    assert conc.json()["status"] == SOLICITACAO_CONCLUIDA

    db_session.refresh(pool)
    assert (pool.conta_token_cifrado or "").strip()

    cfg = db_session.query(FaturamentoCobranca).order_by(FaturamentoCobranca.id.asc()).first()
    assert cfg is not None
    assert (cfg.conta_token_cifrado or "").strip()
    assert (cfg.api_key_cifrada or "").strip()


def test_lista_promove_pronta_quando_tem_token(client, auth_headers, db_session):
    h = auth_headers["admin"]
    criado = client.post(
        "/v1/cobranca/contas-bancarias",
        headers=h,
        json={
            "apelido": "Já liberada",
            "banco_codigo": "033",
            "agencia": "100",
            "conta": "200",
            "carteira": "1",
        },
    )
    assert criado.status_code == 201
    cid = criado.json()["id"]

    db_session.query(CobrancaContaBancaria).filter(CobrancaContaBancaria.id == cid).update(
        {"liberacao_status": LIBERACAO_AGUARDANDO_OPS}
    )
    cfg = db_session.query(FaturamentoCobranca).order_by(FaturamentoCobranca.id.asc()).first()
    if cfg is None:
        cfg = FaturamentoCobranca(provedor="boleto_cloud", ativo=True)
        db_session.add(cfg)
        db_session.flush()
    cfg.api_key_cifrada = encrypt_str("k")
    cfg.conta_token_cifrado = encrypt_str("t")
    db_session.commit()

    lista = client.get("/v1/cobranca/contas-bancarias", headers=h)
    assert lista.status_code == 200
    body = lista.json()
    assert body["emissao_pronta"] is True
    item = next(i for i in body["items"] if i["id"] == cid)
    assert item["liberacao_status"] == LIBERACAO_PRONTA
    assert item["emissao_pronta"] is True
