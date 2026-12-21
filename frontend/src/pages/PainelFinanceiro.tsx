import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, faturamento, type Faturamento } from '../api/client'
import { mensagemFalhaParaToast } from '../api/errorMessage'
import { ResumoAReceberCards } from '../components/faturamento/ResumoAReceberCards'
import { Card } from '../components/ui/Card'
import { CompetenciaSelect } from '../components/ui/CompetenciaSelect'
import { PageContainer, PageHeader } from '../components/ui/PageContainer'
import { Select } from '../components/ui/Select'
import { useToast } from '../components/ui/Toast'
import { useAuth } from '../contexts/AuthContext'
import { temPermissao } from '../lib/permissoes'
import { SemPermissao } from './SemPermissao'

function competenciaAtual(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

/** Resumo do A receber (aging e previsão) — separado da lista de títulos. */
export function PainelFinanceiro() {
  const toast = useToast()
  const { user, isFinanceiroOuAdmin } = useAuth()
  const podeVer = isFinanceiroOuAdmin || temPermissao(user, 'faturamento.ver')

  const [competencia, setCompetencia] = useState(competenciaAtual)
  const [redeId, setRedeId] = useState<number | ''>('')
  const [empresaId, setEmpresaId] = useState<number | ''>('')
  const [tipoTitulo, setTipoTitulo] = useState('')
  const [resumo, setResumo] = useState<Faturamento.ResumoAReceber | null>(null)
  const [loading, setLoading] = useState(true)
  const [forbidden, setForbidden] = useState(false)
  const [contratos, setContratos] = useState<Faturamento.ContratoElegivel[]>([])

  useEffect(() => {
    faturamento
      .listContratosElegiveis()
      .then(setContratos)
      .catch(() => setContratos([]))
  }, [])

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
      if (c.empresa_id) {
        mapa.set(c.empresa_id, c.razao_social || c.empresa_nome || `Empresa #${c.empresa_id}`)
      }
    }
    return [...mapa.entries()].map(([value, label]) => ({ value, label }))
  }, [contratos])

  const load = useCallback(() => {
    setLoading(true)
    setForbidden(false)
    faturamento
      .resumoAReceber({
        competencia: competencia || undefined,
        rede_id: redeId === '' ? undefined : Number(redeId),
        empresa_id: empresaId === '' ? undefined : Number(empresaId),
        tipo: tipoTitulo || undefined,
      })
      .then(setResumo)
      .catch((err) => {
        if (err instanceof ApiError && err.status === 403) {
          setForbidden(true)
          setResumo(null)
          return
        }
        toast.showWarning(mensagemFalhaParaToast(err, 'Não foi possível carregar o painel financeiro.'))
        setResumo(null)
      })
      .finally(() => setLoading(false))
  }, [competencia, redeId, empresaId, tipoTitulo, toast])

  useEffect(() => {
    load()
  }, [load])

  if (!podeVer) {
    return (
      <SemPermissao
        title="Você não tem permissão para ver o painel financeiro."
        detail="Peça ao administrador acesso a faturamento.ver ou vínculo ao setor Financeiro."
      />
    )
  }

  if (forbidden) {
    return (
      <SemPermissao
        title="Você não tem permissão para ver o painel financeiro."
        detail="Peça ao administrador para ajustar seu perfil."
      />
    )
  }

  return (
    <PageContainer>
      <PageHeader
        title="Painel financeiro"
        subtitle="Visão do A receber: a vencer, vencido, aging e previsão do mês."
      />

      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[14rem] max-w-xs flex-1">
            <CompetenciaSelect value={competencia} onChange={setCompetencia} />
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
        </div>
      </Card>

      <ResumoAReceberCards resumo={resumo} loading={loading} />
    </PageContainer>
  )
}
