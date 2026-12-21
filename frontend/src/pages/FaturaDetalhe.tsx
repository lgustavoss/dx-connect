import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ApiError, faturamento, type Faturamento } from '../api/client'
import { mensagemFalhaParaToast } from '../api/errorMessage'
import { FaturaDocumentos } from '../components/faturamento/FaturaDocumentos'
import { Button } from '../components/ui/Button'
import { CadastroFormPageShell } from '../components/ui/CadastroFormPageShell'
import { Card } from '../components/ui/Card'
import { TEXTAREA_FIELD_CLASS } from '../components/ui/Input'
import { useToast } from '../components/ui/Toast'
import { useAuth } from '../contexts/AuthContext'
import { useVoltarAnterior } from '../hooks/useVoltarAnterior'
import { temPermissao } from '../lib/permissoes'
import { SemPermissao } from './SemPermissao'

const STATUS_LABEL: Record<string, string> = {
  aguardando_aprovacao: 'Aguardando aprovação',
  aprovada: 'Aprovada',
  rejeitada: 'Rejeitada',
  cancelada: 'Cancelada',
}

function formatMoney(v: string | number): string {
  const n = typeof v === 'number' ? v : Number(v)
  if (Number.isNaN(n)) return String(v)
  return n.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })
}

function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso.includes('T') ? iso : `${iso}T00:00:00`)
  if (Number.isNaN(d.getTime())) return '—'
  return d.toLocaleDateString('pt-BR')
}

function classeStatus(status: string): string {
  if (status === 'aprovada') return 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300'
  if (status === 'rejeitada') return 'bg-red-50 text-red-800 dark:bg-red-950/40 dark:text-red-300'
  if (status === 'aguardando_aprovacao')
    return 'bg-amber-50 text-amber-900 dark:bg-amber-950/40 dark:text-amber-200'
  return 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300'
}

function passoAtivo(status: string): 1 | 2 | 3 {
  // Conferência + aprovação acontecem juntos na tela; o destaque fica em «Aprovar».
  if (status === 'aguardando_aprovacao') return 2
  if (status === 'aprovada') return 3
  return 1
}

export function FaturaDetalhe() {
  const { id: idParam } = useParams()
  const faturaId = Number(idParam)
  const toast = useToast()
  const navigate = useNavigate()
  const voltarLista = useVoltarAnterior('/faturamento')
  const { user, isFinanceiroOuAdmin } = useAuth()
  const podeVer = isFinanceiroOuAdmin || temPermissao(user, 'faturamento.ver')
  const podeGerar = isFinanceiroOuAdmin || temPermissao(user, 'faturamento.gerar')
  const podeAprovar = isFinanceiroOuAdmin || temPermissao(user, 'faturamento.aprovar')

  const [fatura, setFatura] = useState<Faturamento.Fatura | null>(null)
  const [loading, setLoading] = useState(true)
  const [forbidden, setForbidden] = useState(false)
  const [notFound, setNotFound] = useState(false)
  const [saving, setSaving] = useState(false)
  const [rejeitando, setRejeitando] = useState(false)
  const [motivo, setMotivo] = useState('')
  const [cancelando, setCancelando] = useState(false)
  const [motivoCancelamento, setMotivoCancelamento] = useState('')

  const carregar = useCallback(() => {
    if (!Number.isFinite(faturaId) || faturaId <= 0) {
      setNotFound(true)
      setLoading(false)
      return
    }
    setLoading(true)
    setForbidden(false)
    setNotFound(false)
    faturamento
      .obterFatura(faturaId)
      .then(setFatura)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 403) {
          setForbidden(true)
          setFatura(null)
          return
        }
        if (err instanceof ApiError && err.status === 404) {
          setNotFound(true)
          setFatura(null)
          return
        }
        toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível carregar a fatura.'))
        setFatura(null)
      })
      .finally(() => setLoading(false))
  }, [faturaId, toast])

  useEffect(() => {
    carregar()
  }, [carregar])

  useEffect(() => {
    if (fatura?.status === 'aprovada' && window.location.hash === '#documentos') {
      document.getElementById('fatura-documentos')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }, [fatura?.status, fatura?.id])

  async function aprovar() {
    if (!fatura) return
    setSaving(true)
    try {
      const atual = await faturamento.aprovar(fatura.id)
      setFatura(atual)
      toast.showSuccess(
        'Fatura aprovada. O título a receber já existe — agora anexe ou gere o boleto (e a NFS-e, se houver).',
      )
      navigate(`#documentos`, { replace: true })
      requestAnimationFrame(() => {
        document.getElementById('fatura-documentos')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      })
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível aprovar.'))
    } finally {
      setSaving(false)
    }
  }

  async function confirmarRejeicao() {
    if (!fatura) return
    setSaving(true)
    try {
      await faturamento.rejeitar(fatura.id, motivo)
      toast.showSuccess('Fatura rejeitada.')
      navigate(`/faturamento?competencia=${encodeURIComponent(fatura.competencia)}`)
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível rejeitar.'))
    } finally {
      setSaving(false)
    }
  }

  async function confirmarCancelamento() {
    if (!fatura) return
    setSaving(true)
    try {
      await faturamento.cancelarFatura(fatura.id, motivoCancelamento || undefined)
      toast.showSuccess('Fatura cancelada.')
      navigate(`/faturamento?competencia=${encodeURIComponent(fatura.competencia)}`)
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível cancelar.'))
    } finally {
      setSaving(false)
    }
  }

  if (!podeVer) {
    return (
      <SemPermissao
        title="Você não tem permissão para ver o faturamento."
        detail="A conferência de faturas é só para o setor Financeiro e administradores."
        voltarPara="/faturamento"
        voltarLabel="Voltar ao faturamento"
      />
    )
  }

  if (forbidden) {
    return (
      <SemPermissao
        title="Você não tem permissão para ver esta fatura."
        detail="Peça ao administrador para ajustar seu perfil."
        voltarPara="/faturamento"
        voltarLabel="Voltar ao faturamento"
      />
    )
  }

  const cliente =
    fatura?.razao_social ||
    fatura?.empresa_nome ||
    (fatura?.contrato_id != null
      ? `Contrato #${fatura.contrato_id}`
      : fatura?.empresa_id != null
        ? `Empresa #${fatura.empresa_id}`
        : 'Fatura')

  const passo = fatura ? passoAtivo(fatura.status) : 1

  return (
    <CadastroFormPageShell
      onVoltar={() =>
        navigate(
          fatura
            ? `/faturamento?competencia=${encodeURIComponent(fatura.competencia)}`
            : '/faturamento',
        )
      }
      wide
    >
      {loading ? (
        <Card>
          <p className="text-sm text-slate-500">Carregando fatura…</p>
        </Card>
      ) : notFound || !fatura ? (
        <Card>
          <p className="text-sm text-slate-500">Fatura não encontrada.</p>
          <Button className="mt-3" variant="secondary" onClick={voltarLista}>
            Voltar à lista
          </Button>
        </Card>
      ) : (
        <div className="space-y-6">
          <Card>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <h1 className="text-xl font-semibold text-slate-900 dark:text-slate-50">{cliente}</h1>
                <p className="mt-1 text-sm text-slate-500">
                  Competência {fatura.competencia}
                  {fatura.cnpj ? ` · ${fatura.cnpj}` : ''}
                </p>
                {fatura.empresa_id ? (
                  <Link
                    to={`/empresas/${fatura.empresa_id}`}
                    className="mt-2 inline-flex h-9 items-center rounded-lg bg-slate-100 px-3 text-sm font-medium text-slate-800 ring-1 ring-slate-300/80 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-100 dark:ring-slate-600 dark:hover:bg-slate-700"
                  >
                    Abrir empresa
                  </Link>
                ) : null}
              </div>
              <span
                className={`inline-flex rounded-full px-2.5 py-1 text-xs font-medium ${classeStatus(fatura.status)}`}
              >
                {STATUS_LABEL[fatura.status] || fatura.status}
              </span>
            </div>

            <dl className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Valor</dt>
                <dd className="mt-0.5 text-sm font-medium tabular-nums text-slate-900 dark:text-slate-100">
                  {formatMoney(fatura.valor)}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Vencimento</dt>
                <dd className="mt-0.5 text-sm text-slate-900 dark:text-slate-100">
                  {formatDate(fatura.vencimento)}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">Período</dt>
                <dd className="mt-0.5 text-sm text-slate-900 dark:text-slate-100">
                  {fatura.periodo_inicio && fatura.periodo_fim
                    ? `${formatDate(fatura.periodo_inicio)} – ${formatDate(fatura.periodo_fim)}`
                    : '—'}
                </dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">NFS-e</dt>
                <dd className="mt-0.5 text-sm text-slate-900 dark:text-slate-100">
                  {fatura.emite_nfse ? 'Emite' : 'Não emite'}
                </dd>
              </div>
            </dl>

            {/* Passos do fluxo — deixa claro que aprovar ≠ boleto */}
            <ol className="mt-5 flex flex-wrap gap-2">
              {(
                [
                  [1, 'Conferir valores'],
                  [2, 'Aprovar fatura'],
                  [3, 'Anexar boleto / NFS-e'],
                ] as const
              ).map(([n, label]) => {
                const ativo = passo >= n
                const atual = passo === n || (n === 3 && fatura.status === 'aprovada')
                return (
                  <li
                    key={n}
                    className={`inline-flex items-center gap-2 rounded-lg px-3 py-1.5 text-xs font-medium ${
                      atual
                        ? 'bg-cyan-500/15 text-cyan-800 ring-1 ring-cyan-500/30 dark:text-cyan-200'
                        : ativo
                          ? 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200'
                          : 'bg-slate-50 text-slate-400 dark:bg-slate-900/40 dark:text-slate-500'
                    }`}
                  >
                    <span className="tabular-nums">{n}.</span>
                    {label}
                  </li>
                )
              })}
            </ol>
            <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
              Aprovar libera o título a receber. O boleto (PDF ou «Gerar boleto») vem no passo seguinte — a baixa
              só libera com o boleto anexado.
            </p>
          </Card>

          {fatura.status === 'aguardando_aprovacao' && podeAprovar && !rejeitando && !cancelando ? (
            <Card>
              <p className="text-sm font-medium text-slate-800 dark:text-slate-100">Conferência</p>
              <p className="mt-1 text-xs text-slate-500">
                Confira cliente, valor e vencimento. Ao aprovar, o próximo passo é anexar ou gerar o boleto nesta
                mesma página.
              </p>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button onClick={() => void aprovar()} loading={saving} disabled={saving}>
                  Aprovar fatura
                </Button>
                <Button
                  variant="danger"
                  disabled={saving}
                  onClick={() => {
                    setRejeitando(true)
                    setMotivo('')
                  }}
                >
                  Rejeitar
                </Button>
                <Button
                  variant="secondary"
                  disabled={saving}
                  onClick={() => {
                    setCancelando(true)
                    setMotivoCancelamento('')
                  }}
                >
                  Cancelar fatura
                </Button>
              </div>
            </Card>
          ) : null}

          {rejeitando ? (
            <Card className="space-y-3">
              <p className="text-sm font-medium text-slate-800 dark:text-slate-100">Motivo da rejeição</p>
              <textarea
                className={TEXTAREA_FIELD_CLASS}
                rows={3}
                value={motivo}
                onChange={(e) => setMotivo(e.target.value)}
                placeholder="Explique o que precisa ser corrigido antes de gerar de novo."
              />
              <div className="flex flex-wrap gap-2">
                <Button
                  onClick={() => void confirmarRejeicao()}
                  variant="danger"
                  disabled={saving || motivo.trim().length < 3}
                >
                  Confirmar rejeição
                </Button>
                <Button variant="secondary" disabled={saving} onClick={() => setRejeitando(false)}>
                  Voltar
                </Button>
              </div>
            </Card>
          ) : null}

          {cancelando ? (
            <Card className="space-y-3 border-red-200 dark:border-red-900/60">
              <p className="text-sm font-medium text-slate-800 dark:text-slate-100">Cancelar fatura</p>
              <p className="text-xs text-slate-500">
                A fatura sai da conferência e o título a receber não pago é cancelado junto.
              </p>
              <textarea
                className={TEXTAREA_FIELD_CLASS}
                rows={2}
                value={motivoCancelamento}
                onChange={(e) => setMotivoCancelamento(e.target.value)}
                placeholder="Motivo (opcional)"
              />
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => void confirmarCancelamento()} variant="danger" disabled={saving}>
                  Confirmar cancelamento
                </Button>
                <Button variant="secondary" disabled={saving} onClick={() => setCancelando(false)}>
                  Voltar
                </Button>
              </div>
            </Card>
          ) : null}

          {fatura.status === 'aprovada' && podeAprovar && !cancelando ? (
            <div className="flex justify-end">
              <Button
                variant="secondary"
                onClick={() => {
                  setCancelando(true)
                  setMotivoCancelamento('')
                }}
              >
                Cancelar fatura
              </Button>
            </div>
          ) : null}

          {fatura.rejeicao_motivo ? (
            <p className="text-sm text-slate-600 dark:text-slate-300">
              Motivo da rejeição: {fatura.rejeicao_motivo}
            </p>
          ) : null}

          <div id="fatura-documentos">
            <FaturaDocumentos
              key={fatura.id}
              fatura={fatura}
              podeEditar={podeGerar}
              onChanged={setFatura}
            />
          </div>
        </div>
      )}
    </CadastroFormPageShell>
  )
}
