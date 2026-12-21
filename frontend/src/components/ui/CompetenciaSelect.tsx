import { useId, useMemo } from 'react'
import { Select } from './Select'

const MESES: { value: number; label: string }[] = [
  { value: 1, label: 'Janeiro' },
  { value: 2, label: 'Fevereiro' },
  { value: 3, label: 'Março' },
  { value: 4, label: 'Abril' },
  { value: 5, label: 'Maio' },
  { value: 6, label: 'Junho' },
  { value: 7, label: 'Julho' },
  { value: 8, label: 'Agosto' },
  { value: 9, label: 'Setembro' },
  { value: 10, label: 'Outubro' },
  { value: 11, label: 'Novembro' },
  { value: 12, label: 'Dezembro' },
]

function competenciaAgora(): string {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

function parseCompetencia(valor: string): { ano: number; mes: number } | null {
  const m = /^(\d{4})-(\d{2})$/.exec((valor || '').trim())
  if (!m) return null
  const ano = Number(m[1])
  const mes = Number(m[2])
  if (!Number.isFinite(ano) || mes < 1 || mes > 12) return null
  return { ano, mes }
}

function formatCompetencia(ano: number, mes: number): string {
  return `${ano}-${String(mes).padStart(2, '0')}`
}

export interface CompetenciaSelectProps {
  label?: string
  value: string
  onChange: (value: string) => void
  /** Anos acima/abaixo do ano corrente no Select (padrão 4). */
  anosJanela?: number
  className?: string
  disabled?: boolean
}

/**
 * Seletor mês/ano no padrão do painel (substitui `input type="month"` nativo).
 * Valor sempre `YYYY-MM`. Sem atalho extra — a tela já inicia no mês atual.
 */
export function CompetenciaSelect({
  label = 'Competência',
  value,
  onChange,
  anosJanela = 4,
  className = '',
  disabled,
}: CompetenciaSelectProps) {
  const reactId = useId()
  const parsed = parseCompetencia(value) ?? parseCompetencia(competenciaAgora())!
  const anoAtual = new Date().getFullYear()
  const labelId = `${reactId}-label`

  const anos = useMemo(() => {
    const set = new Set<number>()
    for (let y = anoAtual - anosJanela; y <= anoAtual + anosJanela; y += 1) set.add(y)
    set.add(parsed.ano)
    return [...set].sort((a, b) => b - a).map((y) => ({ value: y, label: String(y) }))
  }, [anoAtual, anosJanela, parsed.ano])

  const mesOptions = MESES.map((m) => ({ value: m.value, label: m.label }))

  return (
    <div className={className}>
      {label ? (
        <span id={labelId} className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300">
          {label}
        </span>
      ) : null}
      <div className="flex items-stretch gap-2" role="group" aria-labelledby={label ? labelId : undefined}>
        <div className="min-w-0 flex-1">
          <Select
            value={parsed.mes}
            onChange={(v) => {
              const mes = Number(v)
              if (!Number.isFinite(mes)) return
              onChange(formatCompetencia(parsed.ano, mes))
            }}
            options={mesOptions}
            disabled={disabled}
            aria-label="Mês da competência"
          />
        </div>
        <div className="w-[5.75rem] shrink-0">
          <Select
            value={parsed.ano}
            onChange={(v) => {
              const ano = Number(v)
              if (!Number.isFinite(ano)) return
              onChange(formatCompetencia(ano, parsed.mes))
            }}
            options={anos}
            disabled={disabled}
            aria-label="Ano da competência"
          />
        </div>
      </div>
    </div>
  )
}
