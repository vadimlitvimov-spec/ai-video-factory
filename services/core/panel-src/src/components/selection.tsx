// Owner 2026-10-19: pick several videos/carousels in a list and act on them at once.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { toast } from 'sonner'
import { Check, ListChecks, X } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

// keys — the cards in the list order; a picked card that left the list (trashed, other tab) drops out by itself.
export function useSelection(keys: string[]) {
  const [picked, setPicked] = useState<Set<string>>(() => new Set())
  const [mode, setMode] = useState(false)
  const last = useRef<string | null>(null)
  const sig = keys.join('\n')
  const live = useMemo(() => new Set(keys), [sig])
  const selected = useMemo(() => new Set([...picked].filter(k => live.has(k))), [picked, live])
  const clear = () => { setPicked(new Set()); setMode(false); last.current = null }
  // Shift+click picks every card between the last clicked one and this one.
  const toggle = (key: string, range = false) => {
    const from = last.current
    setMode(true)
    setPicked(prev => {
      const next = new Set([...prev].filter(k => live.has(k)))
      if (range && from && live.has(from) && from !== key) {
        const a = keys.indexOf(from), b = keys.indexOf(key)
        for (const k of keys.slice(Math.min(a, b), Math.max(a, b) + 1)) next.add(k)
      } else if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
    last.current = key
  }
  const active = mode || selected.size > 0
  useEffect(() => {
    if (!active) return
    // Esc in an open confirm closes only the confirm (a closing one stays in the page while it fades out).
    const on = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.querySelector('[role="dialog"][data-state="open"]')) clear() }
    window.addEventListener('keydown', on)
    return () => window.removeEventListener('keydown', on)
  }, [active])
  return {
    active, count: selected.size, has: (k: string) => selected.has(k), toggle, clear,
    all: () => { setPicked(new Set(keys)); setMode(true) }, start: () => setMode(true),
  }
}
export type Selection = ReturnType<typeof useSelection>

// The card's pick state; toggle(range) — range is Shift held.
export interface CardPick { on: boolean; active: boolean; toggle: (range: boolean) => void }
export const pickOf = (sel: Selection, key: string): CardPick => ({ on: sel.has(key), active: sel.active, toggle: r => sel.toggle(key, r) })

export function PickBox({ pick, className }: { pick: CardPick; className?: string }) {
  return (
    <button type="button" role="checkbox" aria-checked={pick.on} aria-label={pick.on ? 'Снять выбор' : 'Выбрать'} title={pick.on ? 'Снять выбор' : 'Выбрать (Shift — несколько подряд)'}
      onClick={e => { e.preventDefault(); e.stopPropagation(); pick.toggle(e.shiftKey) }}
      className={cn('flex size-6 items-center justify-center rounded-md border shadow-sm transition outline-none focus-visible:ring-[3px] focus-visible:ring-blue-500/30',
        pick.on ? 'border-blue-600 bg-blue-600 text-white' : 'border-gray-300 bg-white/95 text-transparent hover:border-blue-400',
        pick.active ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 focus-visible:opacity-100', className)}>
      <Check className="size-4" strokeWidth={3} />
    </button>
  )
}

export function SelectButton({ sel, total }: { sel: Selection; total: number }) {
  if (sel.active || !total) return null
  return <Button variant="outline" onClick={sel.start}><ListChecks />Выбрать</Button>
}

// Sticks to the bottom of the window while the list scrolls; the actions come as children.
export function SelectionBar({ sel, total, noun, children }: { sel: Selection; total: number; noun: (n: number) => string; children?: ReactNode }) {
  if (!sel.active) return null
  return (
    <div className="pointer-events-none sticky bottom-5 z-30 mt-6 flex justify-center">
      <div className="pointer-events-auto flex flex-wrap items-center gap-2 rounded-xl border border-gray-200 bg-white/95 p-2 shadow-lg backdrop-blur">
        <span className="px-2 text-sm font-medium text-gray-900 tabular-nums">{sel.count ? `Выбрано: ${sel.count} ${noun(sel.count)}` : 'Отметьте карточки'}</span>
        {sel.count < total && <Button variant="ghost" size="sm" onClick={sel.all}>Выбрать все · {total}</Button>}
        {sel.count > 0 && <span className="mx-1 h-6 w-px bg-gray-200" />}
        {sel.count > 0 && children}
        <Button variant="ghost" size="sm" onClick={sel.clear} title="Esc"><X />Отмена</Button>
      </div>
    </div>
  )
}

// One request at a time: send() keeps a single slot for a lost answer (ceh.pending), and the dispatchers start one by one.
export async function runBatch<T>(items: T[], going: string, done: string, call: (x: T) => Promise<any>, extra?: (results: any[]) => string) {
  const id = toast.loading(`${going}: 1 из ${items.length}…`)
  const results: any[] = []
  const failed: string[] = []
  for (const [k, x] of items.entries()) {
    toast.loading(`${going}: ${k + 1} из ${items.length}…`, { id })
    try {
      const r = await call(x)
      if (r?.ok === false) failed.push(r.error || 'отказ')
      else results.push(r)
    } catch (e: any) {
      failed.push(e.message)
      break  // the request may still be pending: the next ones would only be refused
    }
  }
  const text = `${done}: ${results.length} из ${items.length}${extra ? extra(results) : ''}`
  if (failed.length) toast.error(`${text}. Не удалось: ${failed[0]}`, { id })
  else toast.success(text, { id })
  return results
}

// Browser download of each file in turn; Chrome asks once to allow several files from the site.
export async function saveFiles(urls: string[]) {
  if (urls.length > 1) toast.info(`Скачиваю ${urls.length} файлов. Если браузер спросит про несколько файлов — разрешите.`)
  for (const [k, url] of urls.entries()) {
    if (k) await new Promise(r => setTimeout(r, 700))
    const a = document.createElement('a')
    a.href = url; a.download = ''
    document.body.append(a); a.click(); a.remove()
  }
}
