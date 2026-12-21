import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import {
  bancoPorCodigo,
  buscarBancos,
  formatarBancoLabel,
  type BancoBrasileiro,
} from '../../lib/bancosBrasileiros'

export type BancoSelectValue = { codigo: string; nome: string }

export interface BancoSelectProps {
  label?: string
  codigo: string
  nome: string
  onChange: (value: BancoSelectValue) => void
  disabled?: boolean
  className?: string
  hint?: string
}

/**
 * Pesquisa e seleciona banco pelo código COMPE ou nome — evita código/nome inconsistentes.
 */
export function BancoSelect({
  label = 'Banco',
  codigo,
  nome,
  onChange,
  disabled,
  className = '',
  hint,
}: BancoSelectProps) {
  const reactId = useId()
  const id = `banco-select-${reactId}`
  const listboxId = `${id}-listbox`
  const hintId = hint ? `${id}-hint` : undefined

  const [open, setOpen] = useState(false)
  const [busca, setBusca] = useState('')
  const [menuPos, setMenuPos] = useState({ top: 0, left: 0, width: 0, maxH: 280 })

  const triggerRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const selecionado = useMemo(() => {
    const cat = bancoPorCodigo(codigo)
    if (cat) return cat
    if ((codigo || '').trim() || (nome || '').trim()) {
      return { codigo: (codigo || '').trim(), nome: (nome || '').trim() || 'Banco' } satisfies BancoBrasileiro
    }
    return null
  }, [codigo, nome])

  const filtrados = useMemo(() => buscarBancos(busca), [busca])

  const displayText = selecionado
    ? formatarBancoLabel({
        codigo: selecionado.codigo.padStart(3, '0').slice(-3) || selecionado.codigo,
        nome: selecionado.nome,
      })
    : 'Pesquisar banco'

  const updatePosition = () => {
    const el = triggerRef.current
    if (!el) return
    const r = el.getBoundingClientRect()
    const gap = 6
    const margin = 12
    const vh = window.visualViewport?.height ?? window.innerHeight
    const spaceBelow = vh - r.bottom - gap - margin
    const spaceAbove = r.top - gap - margin
    const openBelow = spaceBelow >= 160 || spaceBelow >= spaceAbove
    const maxH = Math.min(320, Math.max(120, openBelow ? spaceBelow : spaceAbove))
    setMenuPos({
      top: openBelow ? r.bottom + gap : Math.max(margin, r.top - gap - maxH),
      left: r.left,
      width: r.width,
      maxH,
    })
  }

  useLayoutEffect(() => {
    if (!open) return
    updatePosition()
    requestAnimationFrame(() => inputRef.current?.focus())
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
      setBusca('')
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [open])

  useEffect(() => {
    if (!open) return
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setOpen(false)
        setBusca('')
      }
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open])

  function escolher(b: BancoBrasileiro) {
    onChange({ codigo: b.codigo, nome: b.nome })
    setOpen(false)
    setBusca('')
  }

  function limpar() {
    onChange({ codigo: '', nome: '' })
    setOpen(false)
    setBusca('')
  }

  const menu =
    open &&
    !disabled &&
    createPortal(
      <div
        ref={menuRef}
        id={listboxId}
        className="fixed z-[600] overflow-hidden rounded-xl border border-slate-200/95 bg-white shadow-xl shadow-slate-200/50 ring-1 ring-slate-900/[0.04] dark:border-slate-600 dark:bg-slate-900 dark:shadow-black/40 dark:ring-white/10"
        style={{
          top: menuPos.top,
          left: menuPos.left,
          width: Math.max(menuPos.width, 280),
          maxHeight: menuPos.maxH,
        }}
      >
        <div className="border-b border-slate-200 p-2 dark:border-slate-700">
          <input
            ref={inputRef}
            type="search"
            value={busca}
            onChange={(e) => setBusca(e.target.value)}
            placeholder="Ex.: 341 — Itaú Unibanco"
            className="box-border h-9 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-slate-500 focus:outline-none focus:ring-1 focus:ring-slate-500 dark:border-slate-600 dark:bg-slate-900/50 dark:text-slate-100 dark:placeholder:text-slate-500 dark:focus:border-cyan-500/60 dark:focus:ring-cyan-500/40"
            aria-controls={listboxId}
            aria-autocomplete="list"
          />
        </div>
        <div role="listbox" className="overflow-y-auto py-1.5" style={{ maxHeight: Math.max(80, menuPos.maxH - 56) }}>
          <button
            type="button"
            role="option"
            aria-selected={!selecionado}
            className="mx-1 flex w-[calc(100%-0.5rem)] rounded-lg px-3 py-2 text-left text-sm text-slate-500 transition-colors hover:bg-slate-50 dark:text-slate-400 dark:hover:bg-slate-800/80"
            onClick={limpar}
          >
            Sem banco
          </button>
          {filtrados.length === 0 ? (
            <p className="px-3 py-2 text-sm text-slate-500">Nenhum banco encontrado.</p>
          ) : (
            filtrados.map((b) => {
              const selected = selecionado?.codigo === b.codigo
              return (
                <button
                  key={b.codigo}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  className={`mx-1 flex w-[calc(100%-0.5rem)] rounded-lg px-3 py-2 text-left text-sm transition-colors hover:bg-slate-50 dark:hover:bg-slate-800/80 ${
                    selected
                      ? 'bg-slate-100/90 font-medium text-slate-900 dark:bg-slate-800 dark:text-slate-100'
                      : 'text-slate-700 dark:text-slate-300'
                  }`}
                  onClick={() => escolher(b)}
                >
                  {formatarBancoLabel(b)}
                </button>
              )
            })
          )}
        </div>
      </div>,
      document.body,
    )

  return (
    <div className={`min-w-0 ${className}`}>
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
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listboxId}
        aria-describedby={hintId}
        onClick={() => {
          if (disabled) return
          setOpen((o) => !o)
          if (!open) setBusca('')
        }}
        className={`box-border flex h-10 w-full items-center justify-between gap-2 rounded-lg border border-slate-300 bg-white px-3 text-left text-sm transition-[border-color,box-shadow] focus:border-slate-500 focus:outline-none focus:ring-1 focus:ring-slate-500 disabled:cursor-not-allowed disabled:bg-slate-50 disabled:opacity-50 dark:border-slate-600 dark:bg-slate-900/50 dark:text-slate-100 dark:focus:border-cyan-500/60 dark:focus:ring-cyan-500/40 dark:disabled:bg-slate-900/30 ${
          selecionado ? 'text-slate-900 dark:text-slate-100' : 'text-slate-500 dark:text-slate-400'
        }`}
      >
        <span className="min-w-0 flex-1 truncate">{displayText}</span>
        <svg
          className="size-4 shrink-0 text-slate-400 dark:text-slate-500"
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
          aria-hidden
        >
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
        </svg>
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
