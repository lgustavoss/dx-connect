import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { createPortal } from 'react-dom'

const MESES = [
  'Janeiro',
  'Fevereiro',
  'Março',
  'Abril',
  'Maio',
  'Junho',
  'Julho',
  'Agosto',
  'Setembro',
  'Outubro',
  'Novembro',
  'Dezembro',
] as const

const DIAS_SEMANA = ['D', 'S', 'T', 'Q', 'Q', 'S', 'S'] as const

const calendarIcon = (
  <svg className="size-4 shrink-0 text-slate-400 dark:text-slate-500" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
    <path
      strokeLinecap="round"
      strokeLinejoin="round"
      strokeWidth={2}
      d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"
    />
  </svg>
)

function parseIso(valor: string): { y: number; m: number; d: number } | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec((valor || '').trim())
  if (!m) return null
  const y = Number(m[1])
  const mo = Number(m[2])
  const d = Number(m[3])
  if (!Number.isFinite(y) || mo < 1 || mo > 12 || d < 1 || d > 31) return null
  const dt = new Date(y, mo - 1, d)
  if (dt.getFullYear() !== y || dt.getMonth() !== mo - 1 || dt.getDate() !== d) return null
  return { y, m: mo, d }
}

function toIso(y: number, m: number, d: number): string {
  return `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`
}

function hojeIso(): string {
  const n = new Date()
  return toIso(n.getFullYear(), n.getMonth() + 1, n.getDate())
}

function formatDisplay(iso: string): string {
  const p = parseIso(iso)
  if (!p) return ''
  return `${String(p.d).padStart(2, '0')}/${String(p.m).padStart(2, '0')}/${p.y}`
}

function diasNoMes(y: number, m: number): number {
  return new Date(y, m, 0).getDate()
}

/** Domingo = 0 (padrão BR dos calendários nativos). */
function primeiroDiaSemana(y: number, m: number): number {
  return new Date(y, m - 1, 1).getDay()
}

export interface DateFieldProps {
  id?: string
  label?: string
  value: string
  onChange: (value: string) => void
  placeholder?: string
  hint?: ReactNode
  disabled?: boolean
  className?: string
  /** Permite limpar (valor `''`). Padrão true. */
  allowClear?: boolean
  'aria-label'?: string
}

/**
 * Campo de data no visual do painel (substitui `input type="date"` nativo).
 * Valor sempre `YYYY-MM-DD` ou `''`.
 */
export function DateField({
  id: idProp,
  label,
  value,
  onChange,
  placeholder = 'dd/mm/aaaa',
  hint,
  disabled,
  className = '',
  allowClear = true,
  'aria-label': ariaLabel,
}: DateFieldProps) {
  const reactId = useId()
  const id = idProp ?? `date-${reactId}`
  const panelId = `${id}-panel`
  const hintId = hint ? `${id}-hint` : undefined

  const [open, setOpen] = useState(false)
  const [menuPos, setMenuPos] = useState({ top: 0, left: 0, width: 280 })
  const parsed = parseIso(value)
  const [viewY, setViewY] = useState(() => parsed?.y ?? new Date().getFullYear())
  const [viewM, setViewM] = useState(() => parsed?.m ?? new Date().getMonth() + 1)

  const triggerRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const p = parseIso(value)
    if (p) {
      setViewY(p.y)
      setViewM(p.m)
    } else {
      const n = new Date()
      setViewY(n.getFullYear())
      setViewM(n.getMonth() + 1)
    }
  }, [open, value])

  const updatePosition = () => {
    const el = triggerRef.current
    if (!el) return
    const r = el.getBoundingClientRect()
    const gap = 6
    const margin = 12
    const vh = window.visualViewport?.height ?? window.innerHeight
    const panelH = 340
    const spaceBelow = vh - r.bottom - gap - margin
    const openBelow = spaceBelow >= panelH || spaceBelow >= r.top - gap - margin
    const width = Math.max(280, Math.min(320, r.width))
    let left = r.left
    const vw = window.visualViewport?.width ?? window.innerWidth
    if (left + width > vw - margin) left = Math.max(margin, vw - margin - width)
    setMenuPos({
      top: openBelow ? r.bottom + gap : Math.max(margin, r.top - gap - panelH),
      left,
      width,
    })
  }

  useLayoutEffect(() => {
    if (!open) return
    updatePosition()
  }, [open])

  useEffect(() => {
    if (!open) return
    const onWin = () => updatePosition()
    window.addEventListener('resize', onWin)
    window.addEventListener('scroll', onWin, true)
    return () => {
      window.removeEventListener('resize', onWin)
      window.removeEventListener('scroll', onWin, true)
    }
  }, [open])

  useEffect(() => {
    if (!open) return
    function onDoc(e: MouseEvent) {
      const t = e.target as Node
      if (triggerRef.current?.contains(t) || menuRef.current?.contains(t)) return
      setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [open])

  useEffect(() => {
    if (!open) return
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  const celulas = useMemo(() => {
    const total = diasNoMes(viewY, viewM)
    const offset = primeiroDiaSemana(viewY, viewM)
    const cells: ({ day: number; iso: string } | null)[] = []
    for (let i = 0; i < offset; i += 1) cells.push(null)
    for (let d = 1; d <= total; d += 1) {
      cells.push({ day: d, iso: toIso(viewY, viewM, d) })
    }
    while (cells.length % 7 !== 0) cells.push(null)
    return cells
  }, [viewY, viewM])

  const hoje = hojeIso()
  const display = value ? formatDisplay(value) : placeholder

  function irMes(delta: number) {
    let m = viewM + delta
    let y = viewY
    if (m < 1) {
      m = 12
      y -= 1
    } else if (m > 12) {
      m = 1
      y += 1
    }
    setViewM(m)
    setViewY(y)
  }

  const menu =
    open &&
    !disabled &&
    createPortal(
      <div
        ref={menuRef}
        id={panelId}
        role="dialog"
        aria-label={label ? `Calendário — ${label}` : 'Calendário'}
        className="fixed z-[600] rounded-xl border border-slate-200/95 bg-white p-3 shadow-xl shadow-slate-200/50 ring-1 ring-slate-900/[0.04] dark:border-slate-600 dark:bg-slate-900 dark:shadow-black/40 dark:ring-white/10"
        style={{ top: menuPos.top, left: menuPos.left, width: menuPos.width }}
      >
        <div className="mb-3 flex items-center justify-between gap-2">
          <button
            type="button"
            className="inline-flex size-8 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
            aria-label="Mês anterior"
            onClick={() => irMes(-1)}
          >
            <svg className="size-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
            </svg>
          </button>
          <p className="text-sm font-medium capitalize text-slate-800 dark:text-slate-100">
            {MESES[viewM - 1]} de {viewY}
          </p>
          <button
            type="button"
            className="inline-flex size-8 items-center justify-center rounded-lg text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
            aria-label="Próximo mês"
            onClick={() => irMes(1)}
          >
            <svg className="size-4" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden>
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
            </svg>
          </button>
        </div>

        <div className="mb-1 grid grid-cols-7 gap-0.5">
          {DIAS_SEMANA.map((d, i) => (
            <div
              key={`${d}-${i}`}
              className="py-1 text-center text-[11px] font-semibold uppercase tracking-wide text-slate-400 dark:text-slate-500"
            >
              {d}
            </div>
          ))}
        </div>

        <div className="grid grid-cols-7 gap-0.5">
          {celulas.map((cell, i) => {
            if (!cell) {
              return <div key={`e-${i}`} className="size-9" />
            }
            const selected = cell.iso === value
            const isHoje = cell.iso === hoje
            return (
              <button
                key={cell.iso}
                type="button"
                onClick={() => {
                  onChange(cell.iso)
                  setOpen(false)
                }}
                className={`inline-flex size-9 items-center justify-center rounded-lg text-sm transition-colors ${
                  selected
                    ? 'bg-gradient-to-r from-cyan-500 to-blue-600 font-semibold text-slate-950 shadow-sm shadow-cyan-500/20'
                    : isHoje
                      ? 'font-medium text-cyan-700 ring-1 ring-cyan-500/50 dark:text-cyan-300 dark:ring-cyan-500/40'
                      : 'text-slate-700 hover:bg-slate-100 dark:text-slate-200 dark:hover:bg-slate-800/80'
                }`}
              >
                {cell.day}
              </button>
            )
          })}
        </div>

        <div className="mt-3 flex items-center justify-between gap-2 border-t border-slate-200 pt-2 dark:border-slate-700">
          {allowClear ? (
            <button
              type="button"
              className="text-xs font-medium text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
              onClick={() => {
                onChange('')
                setOpen(false)
              }}
            >
              Limpar
            </button>
          ) : (
            <span />
          )}
          <button
            type="button"
            className="text-xs font-medium text-cyan-700 hover:underline dark:text-cyan-300"
            onClick={() => {
              const h = hojeIso()
              onChange(h)
              const p = parseIso(h)!
              setViewY(p.y)
              setViewM(p.m)
              setOpen(false)
            }}
          >
            Hoje
          </button>
        </div>
      </div>,
      document.body,
    )

  return (
    <div className={`relative min-w-0 ${className}`}>
      {label ? (
        <label htmlFor={id} className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300">
          {label}
        </label>
      ) : null}
      <button
        ref={triggerRef}
        type="button"
        id={id}
        disabled={disabled}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={ariaLabel ?? label ?? placeholder}
        aria-describedby={hintId}
        onClick={() => !disabled && setOpen((o) => !o)}
        className={`box-border flex h-10 w-full items-center justify-between gap-2 rounded-lg border border-slate-300 bg-white px-3 text-left text-sm transition-[border-color,box-shadow] focus:border-slate-500 focus:outline-none focus:ring-1 focus:ring-slate-500 disabled:cursor-not-allowed disabled:bg-slate-50 disabled:opacity-50 dark:border-slate-600 dark:bg-slate-900/50 dark:text-slate-100 dark:focus:border-cyan-500/60 dark:focus:ring-cyan-500/40 dark:disabled:bg-slate-900/30 ${
          value ? 'text-slate-900 dark:text-slate-100' : 'text-slate-500 dark:text-slate-400'
        }`}
      >
        <span className="min-w-0 flex-1 truncate">{display}</span>
        {calendarIcon}
      </button>
      {hint ? (
        <p id={hintId} className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          {hint}
        </p>
      ) : null}
      {menu}
    </div>
  )
}
