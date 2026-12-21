# Emissão de boleto (Boleto Cloud) — #365

## Visão geral

A geração de boleto no DeskRudder usa o adaptador `ProvedorCobranca` (`backend/app/services/cobranca/`). O provedor atual é o **Boleto Cloud**; a conta bancária (beneficiário) fica na instância e a **API Key** vem do pool Ops (#1392), espelhada na tabela `faturamento_cobranca` (opção A).

## Credenciais

| Onde | O quê | Quem cadastra |
|------|--------|----------------|
| Ops (control-plane) | Pool com **API Key** cifrada + vínculo do cliente | SaaS Ops |
| Instância | Espelho `faturamento_cobranca` (API Key + token de conta) | Automático no vínculo / pull do Ops |
| Instância | Encargos (multa / juros / desconto) em Configurações → Financeiro → Faturamento | `faturamento.politica` |
| Instância | Contas bancárias (agência/conta/carteira de referência) | Financeiro (`faturamento.politica`) |

### Pull da API Key (instância remota)

```
GET /v1/saas/cobranca/emissao-credencial
Authorization: Bearer <SAAS_INSTANCE_INGEST_TOKEN>
```

A instância configura `SAAS_CONTROL_PLANE_INGEST_URL` + `SAAS_INSTANCE_INGEST_TOKEN`. Na primeira emissão sem espelho local, o backend puxa a key, cifra e grava.

### Status mascarado

```
GET /v1/cobranca/provedor
```

Retorna `tem_api_key`, `pool_apelido`, etc. — nunca a key em claro.

## Fluxo de emissão

1. Fatura **aprovada** (ou título avulso em aberto).
2. `POST /v1/faturamento/titulos/{id}/gerar-boleto` (`faturamento.gerar`).
3. Backend monta o payload com `tokenControleUsuario = desk-titulo-{id}` (idempotência) e, se houver política, `boleto.multa` / `boleto.juros` (diário = mensal÷30) / desconto.
4. Adaptador chama `POST …/boletos` no Boleto Cloud.
5. Persiste no título: token, linha digitável, código de barras, Pix, status, `boleto_gerado_em`.
6. Baixa o PDF e anexa como tipo `boleto` na fatura (habilita a trava #1387).
7. Auditoria com ator (o `boleto_token` no payload é redigido). A API de leitura **não** devolve o token — só `boleto_gerado` e os dados úteis à UI.

Chamar de novo com boleto ativo **não** cria outro — devolve o existente. Em erro, grava `boleto_ultimo_erro` e permite retry.

## Cancelamento

Cancelar o título ou a fatura tenta `PUT …/boletos/{token}/baixa` no provedor (best-effort). Falha no BC não bloqueia o cancelamento local.

## RBAC

- Gerar / retry: `faturamento.gerar`
- Ver status / linha / PDF: `faturamento.ver` (já cobre listagens)
- Contas bancárias e espelho manual: `faturamento.politica`

## Testes

`backend/tests/test_boleto_emissao.py` usa adaptador fakeado (sem rede). Coberturas: sucesso + PDF, idempotência, erro com `ultimo_erro`, cancelamento no provedor, RBAC.

## Fora de escopo deste lote

- Conciliação automática (#374)
- Geração automática na aprovação da fatura (follow-up)
- 2ª via no portal (#368B)
- Ocupação de pool / faixa (#1392 restante)
