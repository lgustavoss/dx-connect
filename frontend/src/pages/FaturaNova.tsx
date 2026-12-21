import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  ApiError,
  empresas,
  faturamento,
  type Empresas,
  type Faturamento,
} from '../api/client'
import { coletarTodasPaginas } from '../api/collectPages'
import { mensagemFalhaParaToast } from '../api/errorMessage'
import { Button } from '../components/ui/Button'
import { CadastroFormPageShell } from '../components/ui/CadastroFormPageShell'
import { Card } from '../components/ui/Card'
import { CompetenciaSelect } from '../components/ui/CompetenciaSelect'
import { DateField } from '../components/ui/DateField'
import { FormSection } from '../components/ui/FormSection'
import { Input } from '../components/ui/Input'
import { Select } from '../components/ui/Select'
import { useToast } from '../components/ui/Toast'
import { useAuth } from '../contexts/AuthContext'
import { useVoltarAnterior } from '../hooks/useVoltarAnterior'
import { temPermissao } from '../lib/permissoes'
import { SemPermissao } from './SemPermissao'

function competenciaAtual(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

function sugerirVencimento(comp: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec((comp || '').trim())
  if (!m) return ''
  let ano = Number(m[1])
  let mes = Number(m[2]) + 1
  if (mes > 12) {
    ano += 1
    mes = 1
  }
  return `${ano}-${String(mes).padStart(2, '0')}-10`
}

function formatMoney(v: string | number): string {
  const n = typeof v === 'number' ? v : Number(v)
  if (Number.isNaN(n)) return String(v)
  return n.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' })
}

export function FaturaNova() {
  const toast = useToast()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const voltar = useVoltarAnterior('/faturamento')
  const { user, isFinanceiroOuAdmin } = useAuth()
  const podeGerar = isFinanceiroOuAdmin || temPermissao(user, 'faturamento.gerar')

  const competenciaInicial = searchParams.get('competencia') || competenciaAtual()

  const [modo, setModo] = useState<'contrato' | 'empresa'>('empresa')
  const [competencia, setCompetencia] = useState(competenciaInicial)
  const [contratoId, setContratoId] = useState<number | ''>('')
  const [empresaId, setEmpresaId] = useState<number | ''>('')
  const [valor, setValor] = useState('')
  const [vencimento, setVencimento] = useState(() => sugerirVencimento(competenciaInicial))
  const [periodoInicio, setPeriodoInicio] = useState('')
  const [periodoFim, setPeriodoFim] = useState('')
  const [contratos, setContratos] = useState<Faturamento.ContratoElegivel[]>([])
  const [listaEmpresas, setListaEmpresas] = useState<Empresas.EmpresaListaItem[]>([])
  const [salvando, setSalvando] = useState(false)

  useEffect(() => {
    faturamento
      .listContratosElegiveis()
      .then(setContratos)
      .catch(() => setContratos([]))
    coletarTodasPaginas<Empresas.EmpresaListaItem>((o, l) =>
      empresas.list({ incluir_inativos: false, offset: o, limit: l }),
    )
      .then(setListaEmpresas)
      .catch(() => setListaEmpresas([]))
  }, [])

  useEffect(() => {
    if (modo !== 'empresa') return
    setVencimento(sugerirVencimento(competencia))
  }, [competencia, modo])

  const contratoOptions = useMemo(
    () =>
      contratos.map((c) => ({
        value: c.id,
        label: `${c.razao_social || c.empresa_nome || `Contrato #${c.id}`} — ${formatMoney(c.valor_mensalidade)}${
          c.aguardando_motivo ? ' · aguardando marco' : ''
        }`,
      })),
    [contratos],
  )

  const empresaOptions = useMemo(
    () =>
      listaEmpresas.map((e) => ({
        value: e.id,
        label:
          ('razao_social' in e && e.razao_social ? e.razao_social : null) ||
          e.nome ||
          `Empresa #${e.id}`,
      })),
    [listaEmpresas],
  )

  const podeSalvar =
    modo === 'contrato'
      ? contratoId !== ''
      : empresaId !== '' &&
        Number(valor.replace(',', '.')) > 0 &&
        Boolean(vencimento) &&
        ((periodoInicio === '' && periodoFim === '') ||
          (periodoInicio !== '' && periodoFim !== ''))

  async function salvar() {
    if (modo === 'contrato') {
      if (contratoId === '') {
        toast.showWarning('Escolha o contrato.')
        return
      }
    } else if (empresaId === '') {
      toast.showWarning('Escolha a empresa.')
      return
    } else if (!(Number(valor.replace(',', '.')) > 0)) {
      toast.showWarning('Informe o valor da fatura.')
      return
    } else if (!vencimento) {
      toast.showWarning('Informe a data de vencimento.')
      return
    } else if ((periodoInicio === '') !== (periodoFim === '')) {
      toast.showWarning('Informe início e fim do período, ou deixe os dois em branco.')
      return
    }

    setSalvando(true)
    try {
      if (modo === 'contrato') {
        await faturamento.gerarFatura({
          contrato_id: Number(contratoId),
          competencia: competencia || undefined,
        })
      } else {
        await faturamento.gerarFatura({
          empresa_id: Number(empresaId),
          valor: Number(valor.replace(',', '.')),
          vencimento,
          periodo_inicio: periodoInicio || null,
          periodo_fim: periodoFim || null,
          competencia: competencia || undefined,
        })
      }
      toast.showSuccess('Fatura gerada para conferência.')
      navigate(`/faturamento?competencia=${encodeURIComponent(competencia)}`)
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        toast.showWarning('Você não tem permissão para gerar fatura.')
      } else {
        toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível gerar a fatura.'))
      }
    } finally {
      setSalvando(false)
    }
  }

  if (!podeGerar) {
    return (
      <SemPermissao
        title="Você não tem permissão para gerar fatura."
        detail="Peça ao administrador acesso a faturamento.gerar ou vínculo ao setor Financeiro."
        voltarPara="/faturamento"
        voltarLabel="Voltar ao faturamento"
      />
    )
  }

  return (
    <CadastroFormPageShell onVoltar={voltar}>
      <Card title="Nova fatura">
        <p className="mb-6 text-sm text-slate-600 dark:text-slate-400">
          Gere uma fatura para conferência. Depois você aprova, anexa boleto/NFS-e e acompanha no A receber.
        </p>

        <div className="space-y-6">
          <FormSection title="Competência">
            <div className="max-w-xs">
              <CompetenciaSelect value={competencia} onChange={setCompetencia} />
            </div>
          </FormSection>

          <FormSection title="Origem">
            <div className="grid gap-4 sm:grid-cols-2">
              <Select
                label="Gerar por"
                value={modo}
                onChange={(v) => setModo(v === 'contrato' ? 'contrato' : 'empresa')}
                options={[
                  { value: 'empresa', label: 'Empresa (sem contrato)' },
                  { value: 'contrato', label: 'Contrato' },
                ]}
              />
              {modo === 'contrato' ? (
                <Select
                  label="Contrato"
                  value={contratoId}
                  onChange={(v) => setContratoId(v === '' ? '' : Number(v))}
                  options={contratoOptions}
                  includeEmpty
                  emptyLabel="Escolher contrato…"
                />
              ) : (
                <Select
                  label="Empresa"
                  value={empresaId}
                  onChange={(v) => setEmpresaId(v === '' ? '' : Number(v))}
                  options={empresaOptions}
                  includeEmpty
                  emptyLabel="Escolher empresa…"
                />
              )}
            </div>
            {modo === 'contrato' ? (
              <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                Valor, vencimento e período seguem o contrato e a política em Configurações → Financeiro.
              </p>
            ) : (
              <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
                Sem contrato no DeskRudder: informe valor e vencimento. Período é opcional.
              </p>
            )}
          </FormSection>

          {modo === 'empresa' ? (
            <FormSection title="Valores e datas">
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                <Input
                  label="Valor (R$)"
                  inputMode="decimal"
                  placeholder="0,00"
                  value={valor}
                  onChange={(e) => setValor(e.target.value)}
                />
                <DateField
                  label="Vencimento"
                  value={vencimento}
                  onChange={setVencimento}
                  allowClear={false}
                />
                <DateField
                  label="Período início"
                  value={periodoInicio}
                  onChange={setPeriodoInicio}
                  hint="Opcional"
                />
                <DateField
                  label="Período fim"
                  value={periodoFim}
                  onChange={setPeriodoFim}
                  hint="Opcional"
                />
              </div>
            </FormSection>
          ) : null}

          <div className="flex flex-wrap gap-2 border-t border-slate-200 pt-4 dark:border-slate-700">
            <Button onClick={() => void salvar()} disabled={!podeSalvar} loading={salvando}>
              Gerar fatura
            </Button>
            <Button variant="secondary" onClick={voltar} disabled={salvando}>
              Cancelar
            </Button>
          </div>
        </div>
      </Card>
    </CadastroFormPageShell>
  )
}
