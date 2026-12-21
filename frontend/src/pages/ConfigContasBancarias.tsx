import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ApiError, cobrancaContas, systemSettings, type CobrancaContas, type SystemSettings } from '../api/client'
import { mensagemFalhaParaToast } from '../api/errorMessage'
import { ConfigListPageShell } from '../components/config/ConfigListPageShell'
import { BancoSelect } from '../components/ui/BancoSelect'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { Input } from '../components/ui/Input'
import { useToast } from '../components/ui/Toast'
import { useAuth } from '../contexts/AuthContext'
import { temPermissao } from '../lib/permissoes'
import { SemPermissao } from './SemPermissao'

type FormState = {
  id: number | null
  apelido: string
  bancoCodigo: string
  bancoNome: string
  agencia: string
  agenciaDv: string
  conta: string
  contaDv: string
  carteira: string
  sequencialNossoNumero: string
  ativo: boolean
  padrao: boolean
  notas: string
}

const FORM_VAZIO: FormState = {
  id: null,
  apelido: '',
  bancoCodigo: '',
  bancoNome: '',
  agencia: '',
  agenciaDv: '',
  conta: '',
  contaDv: '',
  carteira: '',
  sequencialNossoNumero: '',
  ativo: true,
  padrao: false,
  notas: '',
}

function contaParaForm(c: CobrancaContas.Conta): FormState {
  return {
    id: c.id,
    apelido: c.apelido,
    bancoCodigo: c.banco_codigo || '',
    bancoNome: c.banco_nome || '',
    agencia: c.agencia || '',
    agenciaDv: c.agencia_dv || '',
    conta: c.conta || '',
    contaDv: c.conta_dv || '',
    carteira: c.carteira || '',
    sequencialNossoNumero: c.sequencial_nosso_numero || '',
    ativo: c.ativo,
    padrao: c.padrao,
    notas: c.notas || '',
  }
}

/** Configurações → Financeiro → Contas bancárias (#1392). */
export function ConfigContasBancarias({ embedded = false }: { embedded?: boolean }) {
  const toast = useToast()
  const { user } = useAuth()
  const podeEditar = temPermissao(user, 'faturamento.politica')
  const [items, setItems] = useState<CobrancaContas.Conta[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [forbidden, setForbidden] = useState(false)
  const [form, setForm] = useState<FormState>(FORM_VAZIO)
  const [editando, setEditando] = useState(false)
  const [empresa, setEmpresa] = useState<SystemSettings.EmpresaSistema | null>(null)

  const [emissaoPronta, setEmissaoPronta] = useState(false)

  const load = useCallback(() => {
    setLoading(true)
    setForbidden(false)
    cobrancaContas
      .listar()
      .then((lista) => {
        setItems(lista.items)
        setEmissaoPronta(Boolean(lista.emissao_pronta))
      })
      .catch((err: unknown) => {
        if (err instanceof ApiError && err.status === 403) {
          setForbidden(true)
          return
        }
        toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível carregar as contas.'))
      })
      .finally(() => setLoading(false))
  }, [toast])

  useEffect(() => {
    load()
  }, [load])

  useEffect(() => {
    systemSettings
      .getEmpresaSistema()
      .then(setEmpresa)
      .catch(() => setEmpresa(null))
  }, [])

  function abrirNovo() {
    setForm(FORM_VAZIO)
    setEditando(true)
  }

  function abrirEdicao(c: CobrancaContas.Conta) {
    setForm(contaParaForm(c))
    setEditando(true)
  }

  function fecharForm() {
    setEditando(false)
    setForm(FORM_VAZIO)
  }

  async function salvar(e: React.FormEvent) {
    e.preventDefault()
    if (!form.apelido.trim()) {
      toast.showWarning('Informe o apelido da conta.')
      return
    }
    const body: CobrancaContas.Upsert = {
      apelido: form.apelido.trim(),
      banco_codigo: form.bancoCodigo.trim() || null,
      banco_nome: form.bancoNome.trim() || null,
      agencia: form.agencia.trim() || null,
      agencia_dv: form.agenciaDv.trim() || null,
      conta: form.conta.trim() || null,
      conta_dv: form.contaDv.trim() || null,
      carteira: form.carteira.trim() || null,
      sequencial_nosso_numero: form.sequencialNossoNumero.trim() || null,
      ativo: form.ativo,
      padrao: form.padrao,
      notas: form.notas.trim() || null,
    }
    setBusy(true)
    try {
      if (form.id == null) {
        await cobrancaContas.criar(body)
        toast.showSuccess('Conta bancária cadastrada.')
      } else {
        await cobrancaContas.atualizar(form.id, body)
        toast.showSuccess('Conta bancária atualizada.')
      }
      fecharForm()
      load()
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível salvar a conta.'))
    } finally {
      setBusy(false)
    }
  }

  async function desativar(id: number) {
    if (!window.confirm('Desativar esta conta bancária?')) return
    setBusy(true)
    try {
      await cobrancaContas.desativar(id)
      toast.showSuccess('Conta desativada.')
      if (form.id === id) fecharForm()
      load()
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível desativar.'))
    } finally {
      setBusy(false)
    }
  }

  async function solicitarLiberacao(id: number) {
    setBusy(true)
    try {
      const row = await cobrancaContas.solicitarLiberacao(id)
      if (row.liberacao_status === 'pronta' || row.emissao_pronta) {
        toast.showSuccess('Emissão já está liberada nesta instalação.')
      } else {
        toast.showSuccess('Solicitação enviada. A equipe DeskRudder configura a emissão.')
      }
      load()
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível solicitar a liberação.'))
    } finally {
      setBusy(false)
    }
  }

  async function verificarLiberacao(id: number) {
    setBusy(true)
    try {
      const row = await cobrancaContas.verificarLiberacao(id)
      if (row.emissao_pronta || row.liberacao_status === 'pronta') {
        toast.showSuccess('Liberação confirmada — já é possível gerar boletos.')
      } else {
        toast.showWarning('Ainda aguardando a configuração no painel Ops.')
      }
      load()
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível verificar a liberação.'))
    } finally {
      setBusy(false)
    }
  }

  const cedenteNome = empresa?.razao_social || empresa?.nome || null
  const cedenteDoc = empresa?.cnpj || null

  return (
    <ConfigListPageShell
      embedded={embedded}
      forbidden={forbidden}
      denied={<SemPermissao title="Só quem gerencia faturamento altera as contas bancárias." />}
      title="Contas bancárias"
      subtitle="Cadastre agência, conta e carteira. A liberação para emitir boletos é feita pela equipe DeskRudder — você não precisa acessar o portal do provedor."
      actions={
        podeEditar ? (
          <Button type="button" onClick={abrirNovo} disabled={editando || busy}>
            Nova conta
          </Button>
        ) : null
      }
    >
      <div className="space-y-4">
        <Card title="Cedente da emissão">
          <p className="text-sm text-slate-600 dark:text-slate-300">
            Boletos saem no nome e CNPJ cadastrados em{' '}
            <Link
              to="/configuracoes/empresa/empresa"
              className="font-medium text-sky-700 underline-offset-2 hover:underline dark:text-sky-300"
            >
              Configurações → Empresa
            </Link>
            . Não é possível emitir em nome de outra empresa.
          </p>
          {cedenteNome || cedenteDoc ? (
            <dl className="mt-3 grid gap-2 sm:grid-cols-2">
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Razão social</dt>
                <dd className="mt-0.5 text-sm text-slate-900 dark:text-slate-100">{cedenteNome || '—'}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">CNPJ</dt>
                <dd className="mt-0.5 text-sm tabular-nums text-slate-900 dark:text-slate-100">
                  {cedenteDoc || '—'}
                </dd>
              </div>
            </dl>
          ) : (
            <p className="mt-3 text-xs text-amber-800 dark:text-amber-200">
              Complete os dados da empresa da instalação antes de emitir boletos.
            </p>
          )}
          <p className="mt-3 text-xs text-slate-500">
            {emissaoPronta
              ? 'Emissão liberada nesta instalação.'
              : 'Depois de salvar a conta, use «Solicitar liberação» para a equipe DeskRudder concluir o cadastro.'}
          </p>
        </Card>

        <Card title="Contas cadastradas">
          {loading ? (
            <p className="text-sm text-slate-500">Carregando…</p>
          ) : items.length === 0 && !editando ? (
            <p className="text-sm text-slate-500">
              Nenhuma conta ainda. Cadastre agência, conta e carteira e solicite a liberação.
            </p>
          ) : (
            <ul className="divide-y divide-slate-200 dark:divide-slate-700">
              {items.map((c) => {
                const status = c.liberacao_status || 'rascunho'
                return (
                <li
                  key={c.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-0 last:pb-0"
                >
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-slate-900 dark:text-slate-50">{c.apelido}</span>
                      {c.padrao ? (
                        <span className="rounded-full bg-sky-100 px-2 py-0.5 text-xs font-semibold text-sky-800 dark:bg-sky-950/40 dark:text-sky-200">
                          Padrão
                        </span>
                      ) : null}
                      <span
                        className={[
                          'rounded-full px-2 py-0.5 text-xs font-semibold',
                          c.ativo
                            ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200'
                            : 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300',
                        ].join(' ')}
                      >
                        {c.ativo ? 'Ativa' : 'Inativa'}
                      </span>
                      <span
                        className={[
                          'rounded-full px-2 py-0.5 text-xs font-semibold',
                          status === 'pronta'
                            ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200'
                            : status === 'aguardando_ops'
                              ? 'bg-amber-100 text-amber-900 dark:bg-amber-950/40 dark:text-amber-100'
                              : 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300',
                        ].join(' ')}
                      >
                        {status === 'pronta'
                          ? 'Pronta para emitir'
                          : status === 'aguardando_ops'
                            ? 'Aguardando liberação'
                            : 'Rascunho'}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500">
                      {[c.banco_nome || c.banco_codigo, c.agencia, c.conta]
                        .filter(Boolean)
                        .join(' · ') || 'Sem dados bancários'}
                    </p>
                  </div>
                  {podeEditar ? (
                    <div className="flex flex-wrap gap-2">
                      <Button
                        type="button"
                        variant="secondary"
                        disabled={editando || busy}
                        onClick={() => abrirEdicao(c)}
                      >
                        Editar
                      </Button>
                      {c.ativo && status === 'rascunho' ? (
                        <Button
                          type="button"
                          disabled={editando || busy}
                          onClick={() => void solicitarLiberacao(c.id)}
                        >
                          Solicitar liberação
                        </Button>
                      ) : null}
                      {c.ativo && status === 'aguardando_ops' ? (
                        <>
                          <Button
                            type="button"
                            variant="secondary"
                            disabled={editando || busy}
                            onClick={() => void verificarLiberacao(c.id)}
                          >
                            Verificar liberação
                          </Button>
                          <Button
                            type="button"
                            variant="secondary"
                            disabled={editando || busy}
                            onClick={() => void solicitarLiberacao(c.id)}
                          >
                            Reenviar dados
                          </Button>
                        </>
                      ) : null}
                      {c.ativo ? (
                        <Button
                          type="button"
                          variant="secondary"
                          disabled={editando || busy}
                          onClick={() => void desativar(c.id)}
                        >
                          Desativar
                        </Button>
                      ) : null}
                    </div>
                  ) : null}
                </li>
              )})}
            </ul>
          )}
        </Card>

        {editando && podeEditar ? (
          <Card title={form.id == null ? 'Nova conta' : `Editar conta #${form.id}`}>
            <form onSubmit={(e) => void salvar(e)} className="grid gap-4 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <Input
                  label="Apelido"
                  value={form.apelido}
                  onChange={(e) => setForm((f) => ({ ...f, apelido: e.target.value }))}
                  required
                  autoComplete="off"
                  hint="Nome interno para identificar esta conta (ex.: Conta principal)."
                />
              </div>
              <div className="sm:col-span-2">
                <BancoSelect
                  codigo={form.bancoCodigo}
                  nome={form.bancoNome}
                  onChange={({ codigo, nome }) =>
                    setForm((f) => ({ ...f, bancoCodigo: codigo, bancoNome: nome }))
                  }
                  hint="Digite o nome ou o número (ex.: 001 — Banco do Brasil)."
                />
              </div>
              <Input
                label="Agência"
                value={form.agencia}
                onChange={(e) => setForm((f) => ({ ...f, agencia: e.target.value }))}
                autoComplete="off"
              />
              <Input
                label="Dígito da agência"
                value={form.agenciaDv}
                onChange={(e) => setForm((f) => ({ ...f, agenciaDv: e.target.value }))}
                autoComplete="off"
                hint="Deixe em branco se o banco não usa dígito na agência."
              />
              <Input
                label="Conta"
                value={form.conta}
                onChange={(e) => setForm((f) => ({ ...f, conta: e.target.value }))}
                autoComplete="off"
              />
              <Input
                label="Dígito da conta"
                value={form.contaDv}
                onChange={(e) => setForm((f) => ({ ...f, contaDv: e.target.value }))}
                autoComplete="off"
              />
              <Input
                label="Carteira"
                value={form.carteira}
                onChange={(e) => setForm((f) => ({ ...f, carteira: e.target.value }))}
                autoComplete="off"
                hint="Código da carteira de cobrança contratada com o banco."
              />
              <Input
                label="Sequencial do nosso número"
                value={form.sequencialNossoNumero}
                onChange={(e) => setForm((f) => ({ ...f, sequencialNossoNumero: e.target.value }))}
                autoComplete="off"
                hint="Número inicial da sequência do nosso número (informado pelo banco)."
              />
              <div className="sm:col-span-2">
                <Input
                  label="Observações internas"
                  value={form.notas}
                  onChange={(e) => setForm((f) => ({ ...f, notas: e.target.value }))}
                  autoComplete="off"
                  hint="Só para a equipe — não aparece no boleto."
                />
              </div>
              <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-200">
                <input
                  type="checkbox"
                  checked={form.ativo}
                  onChange={(e) => setForm((f) => ({ ...f, ativo: e.target.checked }))}
                  className="size-4 rounded border-slate-300"
                />
                Conta ativa
              </label>
              <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-200">
                <input
                  type="checkbox"
                  checked={form.padrao}
                  onChange={(e) => setForm((f) => ({ ...f, padrao: e.target.checked }))}
                  className="size-4 rounded border-slate-300"
                />
                Conta padrão (referência)
              </label>
              <div className="flex flex-wrap justify-end gap-2 sm:col-span-2">
                <Button type="button" variant="secondary" onClick={fecharForm} disabled={busy}>
                  Cancelar
                </Button>
                <Button type="submit" loading={busy}>
                  Salvar
                </Button>
              </div>
            </form>
          </Card>
        ) : null}
      </div>
    </ConfigListPageShell>
  )
}
