import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  ApiError,
  faturamento,
  type Faturamento,
} from '../api/client'
import { mensagemFalhaParaToast } from '../api/errorMessage'
import { TitulosReceber } from '../components/faturamento/TitulosReceber'
import { Button } from '../components/ui/Button'
import { Card } from '../components/ui/Card'
import { CompetenciaSelect } from '../components/ui/CompetenciaSelect'
import { IconEye } from '../components/ui/IconEye'
import { Input } from '../components/ui/Input'
import { PageContainer, PageHeader } from '../components/ui/PageContainer'
import { Select } from '../components/ui/Select'
import { useToast } from '../components/ui/Toast'
import { useAuth } from '../contexts/AuthContext'
import { temPermissao } from '../lib/permissoes'
import { SemPermissao } from './SemPermissao'

const STATUS_LABEL: Record<string, string> = {
  aguardando_aprovacao: 'Aguardando aprovação',
  aprovada: 'Aprovada',
  rejeitada: 'Rejeitada',
  cancelada: 'Cancelada',
}

const STATUS_FILTROS = ['', 'aguardando_aprovacao', 'aprovada', 'rejeitada'] as const

function competenciaAtual(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

const BTN_ICO = 'h-8 w-8 !px-0 shrink-0'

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

function seloDocs(f: Faturamento.Fatura): string {
  if (f.status !== 'aprovada') return ''
  if (f.documentos_completos) return 'Completos'
  const tipos = new Set((f.anexos ?? []).map((a) => a.tipo))
  if (tipos.has('boleto') || tipos.has('nfse_pdf')) return 'Parcial'
  return 'Pendente'
}

function classeStatus(status: string): string {
  if (status === 'aprovada') return 'bg-emerald-50 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300'
  if (status === 'rejeitada') return 'bg-red-50 text-red-800 dark:bg-red-950/40 dark:text-red-300'
  if (status === 'aguardando_aprovacao')
    return 'bg-amber-50 text-amber-900 dark:bg-amber-950/40 dark:text-amber-200'
  return 'bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300'
}

function normalizarBusca(q: string): string {
  return q
    .trim()
    .toLowerCase()
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .replace(/\s+/g, ' ')
}

function faturaCasaComBusca(f: Faturamento.Fatura, q: string): boolean {
  if (!q) return true
  const valorStr = String(f.valor ?? '')
  const haystack = normalizarBusca(
    [
      f.razao_social,
      f.empresa_nome,
      f.cnpj,
      f.competencia,
      valorStr,
      valorStr.replace('.', ','),
      formatMoney(f.valor),
      STATUS_LABEL[f.status] || f.status,
      f.contrato_id != null ? `contrato ${f.contrato_id}` : '',
      f.empresa_id != null ? `empresa ${f.empresa_id}` : '',
    ]
      .filter(Boolean)
      .join(' '),
  )
  return q.split(' ').every((termo) => termo === '' || haystack.includes(termo))
}

function tituloCasaComBusca(t: Faturamento.Titulo, q: string): boolean {
  if (!q) return true
  const valorStr = String(t.valor ?? '')
  const haystack = normalizarBusca(
    [
      t.razao_social,
      t.empresa_nome,
      t.cnpj,
      t.competencia,
      t.tipo,
      valorStr,
      valorStr.replace('.', ','),
      formatMoney(t.valor),
      t.status,
      t.rede_nome,
    ]
      .filter(Boolean)
      .join(' '),
  )
  return q.split(' ').every((termo) => termo === '' || haystack.includes(termo))
}

export function Faturamento() {
  const toast = useToast()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { user, isFinanceiroOuAdmin } = useAuth()
  const podeGerar = isFinanceiroOuAdmin || temPermissao(user, 'faturamento.gerar')
  const podeAprovar = isFinanceiroOuAdmin || temPermissao(user, 'faturamento.aprovar')
  const [list, setList] = useState<Faturamento.Fatura[]>([])
  const [contratos, setContratos] = useState<Faturamento.ContratoElegivel[]>([])
  const [loading, setLoading] = useState(true)
  const [forbidden, setForbidden] = useState(false)
  const [status, setStatus] = useState('')
  const [competencia, setCompetencia] = useState(
    () => searchParams.get('competencia') || competenciaAtual(),
  )
  const [gerando, setGerando] = useState(false)
  const [emiteNfse, setEmiteNfse] = useState<'' | 'sim' | 'nao'>('')
  const [aba, setAba] = useState<'faturas' | 'receber'>('faturas')
  const [titulos, setTitulos] = useState<Faturamento.Titulo[]>([])
  const [tituloStatus, setTituloStatus] = useState('')
  const [loadingTitulos, setLoadingTitulos] = useState(false)
  const [redeId, setRedeId] = useState<number | ''>('')
  const [empresaId, setEmpresaId] = useState<number | ''>('')
  const [tipoTitulo, setTipoTitulo] = useState('')
  const [exportandoCsv, setExportandoCsv] = useState(false)
  const [busca, setBusca] = useState('')

  const load = useCallback(() => {
    setLoading(true)
    setForbidden(false)
    faturamento
      .listFaturas({
        competencia: competencia || undefined,
        status: status || undefined,
        emite_nfse: emiteNfse === 'sim' ? true : emiteNfse === 'nao' ? false : undefined,
      })
      .then(setList)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 403) {
          setForbidden(true)
          setList([])
          return
        }
        toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível carregar as faturas.'))
        setList([])
      })
      .finally(() => setLoading(false))
  }, [competencia, status, emiteNfse, toast])

  useEffect(() => {
    load()
  }, [load])

  const loadTitulos = useCallback(() => {
    setLoadingTitulos(true)
    faturamento
      .listTitulos({
        competencia: competencia || undefined,
        status: tituloStatus || undefined,
        rede_id: redeId === '' ? undefined : Number(redeId),
        empresa_id: empresaId === '' ? undefined : Number(empresaId),
        tipo: tipoTitulo || undefined,
      })
      .then(setTitulos)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 403) {
          setForbidden(true)
          setTitulos([])
          return
        }
        toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível carregar os títulos.'))
        setTitulos([])
      })
      .finally(() => setLoadingTitulos(false))
  }, [competencia, tituloStatus, redeId, empresaId, tipoTitulo, toast])

  useEffect(() => {
    if (aba === 'receber') loadTitulos()
  }, [aba, loadTitulos])

  useEffect(() => {
    faturamento
      .listContratosElegiveis()
      .then(setContratos)
      .catch(() => setContratos([]))
  }, [])

  /** Abre a página da fatura nos documentos (badge "sem boleto", #1387). */
  const verAnexosDaFatura = useCallback(
    (faturaId: number) => {
      navigate(`/faturamento/${faturaId}#documentos`)
    },
    [navigate],
  )

  const abrirFatura = useCallback(
    (faturaId: number) => {
      navigate(`/faturamento/${faturaId}`)
    },
    [navigate],
  )

  const aguardandoMarco = useMemo(() => contratos.filter((c) => c.aguardando_motivo), [contratos])
  const buscaNorm = useMemo(() => normalizarBusca(busca), [busca])
  const listFiltrada = useMemo(
    () => list.filter((f) => faturaCasaComBusca(f, buscaNorm)),
    [list, buscaNorm],
  )
  const titulosFiltrados = useMemo(
    () => titulos.filter((t) => tituloCasaComBusca(t, buscaNorm)),
    [titulos, buscaNorm],
  )

  async function gerarMes() {
    setGerando(true)
    try {
      const r = await faturamento.gerarCompetencia({ competencia: competencia || undefined })
      const novas = r.criadas
      const reabertas = r.reabertas ?? 0
      const aguardando = r.aguardando ?? 0
      if (novas || reabertas || aguardando) {
        const partes = [
          novas ? `${novas} nova(s)` : null,
          reabertas ? `${reabertas} rejeitada(s) reaberta(s)` : null,
          aguardando ? `${aguardando} aguardando marco (primeira venda/implantação)` : null,
        ].filter(Boolean)
        toast.showSuccess(`${partes.join(', ')} em ${r.competencia}.`)
      } else {
        toast.showSuccess(`Nenhuma fatura nova — ${r.existentes} já existiam em ${r.competencia}.`)
      }
      load()
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível gerar as faturas do mês.'))
    } finally {
      setGerando(false)
    }
  }

  const redeOptions = useMemo(() => {
    const mapa = new Map<number, string>()
    for (const c of contratos) {
      if (c.rede_id) mapa.set(c.rede_id, c.rede_nome || `Rede #${c.rede_id}`)
    }
    return [...mapa.entries()].map(([value, label]) => ({ value, label }))
  }, [contratos])

  const empresaOptions = useMemo(() => {
    const mapa = new Map<number, string>()
    for (const c of contratos) {
      if (c.empresa_id) mapa.set(c.empresa_id, c.razao_social || c.empresa_nome || `Empresa #${c.empresa_id}`)
    }
    return [...mapa.entries()].map(([value, label]) => ({ value, label }))
  }, [contratos])

  async function exportarCsv() {
    setExportandoCsv(true)
    try {
      const blob = await faturamento.exportarTitulosCsv({
        competencia: competencia || undefined,
        status: tituloStatus || undefined,
        rede_id: redeId === '' ? undefined : Number(redeId),
        empresa_id: empresaId === '' ? undefined : Number(empresaId),
        tipo: tipoTitulo || undefined,
      })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `a-receber-${competencia || 'todos'}.csv`
      a.click()
      URL.revokeObjectURL(url)
      toast.showSuccess('CSV do A receber exportado.')
    } catch (err) {
      toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível exportar o CSV.'))
    } finally {
      setExportandoCsv(false)
    }
  }

  if (forbidden) {
    return (
      <SemPermissao
        title="Você não tem permissão para ver o faturamento."
        detail="A conferência de faturas é só para o setor Financeiro e administradores."
        voltarPara="/"
        voltarLabel="Voltar para o Dashboard"
      />
    )
  }

  return (
    <PageContainer>
      <PageHeader
        title="Faturamento"
        subtitle="Confera as faturas do mês, aprove e anexe boleto e NFS-e."
        actions={
          podeGerar ? (
            <div className="flex flex-wrap gap-2">
              {aba === 'faturas' ? (
                <Button
                  variant="secondary"
                  onClick={() => void gerarMes()}
                  disabled={gerando}
                  loading={gerando}
                >
                  Reabrir rejeitadas
                </Button>
              ) : null}
              <Button
                onClick={() =>
                  navigate(`/faturamento/nova?competencia=${encodeURIComponent(competencia)}`)
                }
              >
                Nova fatura
              </Button>
            </div>
          ) : undefined
        }
      />

      <div className="flex flex-wrap gap-2">
        {(
          [
            ['faturas', 'Faturas'],
            ['receber', 'A receber'],
          ] as const
        ).map(([valor, label]) => (
          <button
            key={valor}
            type="button"
            onClick={() => setAba(valor)}
            className={`rounded-lg px-3 py-1.5 text-sm font-medium transition ${
              aba === valor
                ? 'bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900'
                : 'bg-slate-100 text-slate-700 hover:bg-slate-200 dark:bg-slate-800 dark:text-slate-200'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {aba === 'faturas' && aguardandoMarco.length > 0 ? (
        <p className="rounded-lg border border-amber-200 bg-amber-50/80 px-3 py-2 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
          <span className="font-medium">{aguardandoMarco.length} contrato(s)</span> aguardando marco (primeira
          venda/implantação) — a mensalidade não nasce até o marco no contrato.
        </p>
      ) : null}

      {aba === 'receber' ? (
        <>
          <Card>
            <div className="flex flex-wrap items-end gap-3">
              <div className="min-w-[14rem] max-w-sm flex-[2] basis-[14rem]">
                <Input
                  label="Buscar"
                  placeholder="Cliente, valor, competência…"
                  value={busca}
                  onChange={(e) => setBusca(e.target.value)}
                />
              </div>
              <div className="min-w-[14rem] max-w-xs flex-1">
                <CompetenciaSelect value={competencia} onChange={setCompetencia} />
              </div>
              <div className="w-40">
                <Select
                  label="Status"
                  labelStyle="overline"
                  value={tituloStatus}
                  onChange={(v) => setTituloStatus(String(v))}
                  options={[
                    { value: 'aberto', label: 'Em aberto' },
                    { value: 'vencido', label: 'Vencidos' },
                    { value: 'pago', label: 'Pagos' },
                    { value: 'cancelado', label: 'Cancelados' },
                  ]}
                  includeEmpty
                  emptyLabel="Todos"
                />
              </div>
              <div className="w-40">
                <Select
                  label="Tipo"
                  labelStyle="overline"
                  value={tipoTitulo}
                  onChange={(v) => setTipoTitulo(String(v))}
                  options={[
                    { value: 'mensalidade', label: 'Mensalidade' },
                    { value: 'implantacao', label: 'Implantação' },
                    { value: 'multa', label: 'Multa' },
                  ]}
                  includeEmpty
                  emptyLabel="Todos"
                />
              </div>
              <div className="w-44">
                <Select
                  label="Rede"
                  labelStyle="overline"
                  value={redeId}
                  onChange={(v) => {
                    setRedeId(v === '' ? '' : Number(v))
                    setEmpresaId('')
                  }}
                  options={redeOptions}
                  includeEmpty
                  emptyLabel="Todas"
                />
              </div>
              <div className="min-w-[12rem] flex-1 basis-[12rem]">
                <Select
                  label="Empresa"
                  labelStyle="overline"
                  value={empresaId}
                  onChange={(v) => setEmpresaId(v === '' ? '' : Number(v))}
                  options={empresaOptions}
                  includeEmpty
                  emptyLabel="Todas"
                />
              </div>
              <Button
                variant="secondary"
                onClick={() => void exportarCsv()}
                disabled={exportandoCsv}
                loading={exportandoCsv}
                className="whitespace-nowrap"
              >
                Exportar CSV
              </Button>
            </div>
          </Card>
          <TitulosReceber
            titulos={titulosFiltrados}
            loading={loadingTitulos}
            podeBaixar={podeAprovar}
            podeGerar={podeGerar}
            onVerAnexos={verAnexosDaFatura}
            onAtualizado={(atual) => {
              setTitulos((prev) => prev.map((x) => (x.id === atual.id ? atual : x)))
              loadTitulos()
            }}
          />
        </>
      ) : null}

      {aba === 'faturas' ? (
      <>
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[14rem] max-w-sm flex-[2] basis-[14rem]">
            <Input
              label="Buscar"
              placeholder="Cliente, valor, competência…"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
            />
          </div>
          <div className="min-w-[14rem] max-w-xs flex-1">
            <CompetenciaSelect value={competencia} onChange={setCompetencia} />
          </div>
          <div className="w-48">
            <Select
              label="Estado"
              labelStyle="overline"
              value={status}
              onChange={(v) => setStatus(String(v))}
              options={STATUS_FILTROS.filter((s) => s !== '').map((s) => ({
                value: s,
                label: STATUS_LABEL[s],
              }))}
              includeEmpty
              emptyLabel="Todos"
            />
          </div>
          <div className="w-40">
            <Select
              label="NFS-e"
              labelStyle="overline"
              value={emiteNfse}
              onChange={(v) => setEmiteNfse(v === 'sim' || v === 'nao' ? v : '')}
              options={[
                { value: 'sim', label: 'Emite' },
                { value: 'nao', label: 'Não emite' },
              ]}
              includeEmpty
              emptyLabel="Todas"
            />
          </div>
        </div>
      </Card>

      <Card>
        {loading ? (
          <p className="text-sm text-slate-500">Carregando faturas…</p>
        ) : list.length === 0 ? (
          <p className="text-sm text-slate-500">Nenhuma fatura nesta competência.</p>
        ) : listFiltrada.length === 0 ? (
          <p className="text-sm text-slate-500">Nenhuma fatura corresponde à busca.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500 dark:border-slate-700">
                  <th className="px-4 py-3 font-medium">Cliente</th>
                  <th className="px-4 py-3 font-medium">Competência</th>
                  <th className="px-4 py-3 font-medium">Valor</th>
                  <th className="px-4 py-3 font-medium">Vencimento</th>
                  <th className="px-4 py-3 font-medium">Período coberto</th>
                  <th className="px-4 py-3 font-medium">NFS-e</th>
                  <th className="px-4 py-3 font-medium">Documentos</th>
                  <th className="px-4 py-3 font-medium">A receber</th>
                  <th className="px-4 py-3 font-medium">Estado</th>
                  <th className="px-4 py-3 font-medium whitespace-nowrap">Ações</th>
                </tr>
              </thead>
              <tbody>
                {listFiltrada.map((f) => (
                  <tr
                    key={f.id}
                    className="cursor-pointer border-b border-slate-100 last:border-0 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-900/40"
                    onClick={() => abrirFatura(f.id)}
                  >
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-800 dark:text-slate-100">
                        {f.razao_social ||
                          f.empresa_nome ||
                          (f.contrato_id != null
                            ? `Contrato #${f.contrato_id}`
                            : f.empresa_id != null
                              ? `Empresa #${f.empresa_id}`
                              : '—')}
                      </div>
                      <div className="font-mono text-xs text-slate-500">{f.cnpj || '—'}</div>
                    </td>
                    <td className="px-4 py-3 tabular-nums">{f.competencia}</td>
                    <td className="px-4 py-3 tabular-nums">{formatMoney(f.valor)}</td>
                    <td className="px-4 py-3">{formatDate(f.vencimento)}</td>
                    <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-300">
                      {f.periodo_inicio && f.periodo_fim
                        ? `${formatDate(f.periodo_inicio)} – ${formatDate(f.periodo_fim)}`
                        : '—'}
                    </td>
                    <td className="px-4 py-3">{f.emite_nfse ? 'Sim' : 'Não'}</td>
                    <td className="px-4 py-3">
                      {f.status === 'aprovada' ? (
                        <span className="text-xs text-slate-600 dark:text-slate-300">{seloDocs(f)}</span>
                      ) : (
                        <span className="text-xs text-slate-400">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      {f.titulo ? (
                        <span className="text-xs text-slate-600 dark:text-slate-300">
                          {f.titulo.status === 'pago'
                            ? 'Pago'
                            : f.titulo.status === 'vencido'
                              ? 'Vencido'
                              : 'Em aberto'}
                        </span>
                      ) : (
                        <span className="text-xs text-slate-400">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex rounded-full px-2 py-0.5 text-xs font-medium ${classeStatus(f.status)}`}>
                        {STATUS_LABEL[f.status] || f.status}
                      </span>
                      {f.rejeicao_motivo ? (
                        <p className="mt-1 max-w-xs text-xs text-slate-500">{f.rejeicao_motivo}</p>
                      ) : null}
                    </td>
                    <td className="px-4 py-3 align-middle" onClick={(e) => e.stopPropagation()}>
                      <Button
                        variant="ghost"
                        className={BTN_ICO}
                        title="Abrir fatura"
                        aria-label={`Abrir fatura de ${f.razao_social || f.empresa_nome || f.id}`}
                        onClick={() => abrirFatura(f.id)}
                      >
                        <IconEye className="size-4" ariaHidden={false} />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      </>
      ) : null}
    </PageContainer>
  )
}
