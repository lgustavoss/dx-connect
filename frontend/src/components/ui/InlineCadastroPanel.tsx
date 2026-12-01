import { useEffect, useRef, type ReactNode } from 'react'
import { Card } from './Card'
import { Button } from './Button'

type PanelProps = {
  title: string
  className?: string
  children: ReactNode
  /** Rola suavemente até o formulário ao abrir. */
  scrollIntoView?: boolean
}

export function InlineCadastroPanel({ title, className = '', children, scrollIntoView = true }: PanelProps) {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!scrollIntoView) return
    ref.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [scrollIntoView, title])

  return (
    <div ref={ref} className="scroll-mt-24">
      <Card title={title} className={className}>
        {children}
      </Card>
    </div>
  )
}

type FooterProps = {
  onCancel: () => void
  saving?: boolean
  submitLabel?: string
}

export function InlineCadastroFooter({ onCancel, saving, submitLabel = 'Salvar' }: FooterProps) {
  return (
    <div className="fixed inset-x-0 bottom-0 z-40 border-t border-slate-200 bg-white px-4 pt-4 pb-[max(1rem,env(safe-area-inset-bottom))] shadow-[0_-8px_20px_rgba(15,23,42,0.08)] md:left-[var(--sidebar-w,80px)] md:px-6 dark:border-slate-800 dark:bg-slate-900 dark:shadow-[0_-8px_20px_rgba(0,0,0,0.22)]">
      <div className="mx-auto flex w-full max-w-[calc(72rem+3rem)] flex-col-reverse gap-2 sm:flex-row sm:justify-end">
        <Button type="button" variant="cancel" className="w-full sm:w-auto" onClick={onCancel}>
          Cancelar
        </Button>
        <Button type="submit" loading={saving} className="w-full sm:w-auto">
          {submitLabel}
        </Button>
      </div>
    </div>
  )
}
