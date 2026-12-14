// Shared light layout pieces: page header, white panel, definition rows, confirm dialog.
import { useState, type ReactNode } from 'react'
import { Loader2 } from 'lucide-react'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export function PageHeader({ title, subtitle, actions, back }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode; back?: ReactNode }) {
  return (
    <div className="mb-6">
      {back}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-3xl font-bold text-gray-900 tracking-tight">{title}</h1>
          {subtitle && <p className="text-gray-600 mt-1">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      </div>
    </div>
  )
}

export function Panel({ title, description, actions, children, className }: { title?: ReactNode; description?: ReactNode; actions?: ReactNode; children?: ReactNode; className?: string }) {
  return (
    <section className={cn('rounded-xl border border-gray-200 bg-white p-5 shadow-sm', className)}>
      {(title || actions) && (
        <div className="mb-4 flex items-start justify-between gap-3">
          <div>
            {title && <h2 className="text-sm font-semibold text-gray-900">{title}</h2>}
            {description && <p className="text-xs text-gray-500 mt-0.5">{description}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </section>
  )
}

export function Rows({ rows }: { rows: [ReactNode, ReactNode, string?][] }) {
  return (
    <dl className="divide-y divide-gray-100 text-sm">
      {rows.map(([k, v, tone], i) => (
        <div key={i} className="flex items-baseline justify-between gap-4 py-2 first:pt-0 last:pb-0">
          <dt className="text-gray-500">{k}</dt>
          <dd className={cn('text-right text-gray-900', tone)}>{v}</dd>
        </div>
      ))}
    </dl>
  )
}

export function Loading({ text = 'Загружаем…' }: { text?: string }) {
  return <div className="flex items-center justify-center gap-2 py-24 text-gray-500"><Loader2 className="size-4 animate-spin" />{text}</div>
}

export const backLink = (href: string, label: string) => (
  <a href={href} className="mb-3 inline-flex items-center gap-1.5 text-sm text-gray-500 hover:text-gray-900">← {label}</a>
)

// A confirm step for actions that change production (stop, trash, start/stop the network).
export function useConfirm() {
  const [state, setState] = useState<null | { title: string; text: string; action: string; danger?: boolean; run: () => Promise<void> }>(null)
  const [busy, setBusy] = useState(false)
  const dialog = (
    <Dialog open={!!state} onOpenChange={o => { if (!o && !busy) setState(null) }}>
      <DialogContent className="bg-white">
        <DialogHeader>
          <DialogTitle>{state?.title}</DialogTitle>
          <DialogDescription>{state?.text}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" disabled={busy} onClick={() => setState(null)}>Отмена</Button>
          <Button disabled={busy} className={state?.danger ? 'bg-red-600 hover:bg-red-700 text-white' : 'bg-blue-600 hover:bg-blue-700 text-white'}
            onClick={async () => { if (!state) return; setBusy(true); try { await state.run() } finally { setBusy(false); setState(null) } }}>
            {busy && <Loader2 className="animate-spin" />}{state?.action}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
  return { confirm: setState, dialog }
}
