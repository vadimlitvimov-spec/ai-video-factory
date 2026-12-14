// Owner 2026-10-31 «не могу понять ролик остановился или работает»: one look tells who is on the order and whether it moves.
import { cn } from '@/lib/utils'
import { minutes, when } from '@/lib/format'
import type { Live } from '@/lib/types'
import { Panel, Rows } from '@/components/page'

const MODES: Record<Live['mode'], { dot: string; label: string; box: string }> = {
  working: { dot: 'bg-green-500 animate-pulse', label: 'Работает', box: 'border-green-300' },
  waiting: { dot: 'bg-amber-500', label: 'Стоит и ждёт', box: 'border-amber-300 bg-amber-50/40' },
  stalled: { dot: 'bg-red-500', label: 'Похоже, завис', box: 'border-red-300 bg-red-50/40' },
  stopped: { dot: 'bg-zinc-400', label: 'Остановлен', box: '' },
}
const age = (v?: string | null) => (v ? minutes(Math.max(0, Math.round((Date.now() - Date.parse(v)) / 60000))) : '')

export function OrderNow({ live }: { live: Live }) {
  const mode = MODES[live.mode]
  const quiet = age(live.moved_at)
  const rows: [string, string][] = [
    ...(live.who ? [['Кто', live.who]] as [string, string][] : []),
    [live.mode === 'waiting' ? 'Ждёт уже' : 'На этапе', age(live.since) || 'только начал'],
    ...(live.until ? [['Продолжит после', when(live.until)]] as [string, string][] : []),
    ...(live.mode === 'working' || live.mode === 'stalled'
      ? [['Последнее движение', quiet === '0 мин' ? 'только что' : `${quiet} назад`]] as [string, string][] : []),
    ...(live.background.length ? [['Параллельно', live.background.join(', ')]] as [string, string][] : []),
  ]
  return (
    <Panel title="Сейчас" className={mode.box}
      actions={<span className="inline-flex items-center gap-1.5 text-xs font-medium text-gray-700"><span className={cn('size-2 rounded-full', mode.dot)} />{mode.label}</span>}>
      <p className="text-sm font-medium text-gray-900">{live.title}</p>
      {live.text && <p className="mt-1 whitespace-pre-wrap text-sm text-gray-600">{live.text}</p>}
      <div className="mt-3"><Rows rows={rows} /></div>
      {live.agents.length > 1 && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {live.agents.map(a => <span key={a.tag} title={a.model} className="rounded-md bg-gray-100 px-2 py-0.5 text-[11px] font-medium text-gray-700">{a.name}</span>)}
        </div>
      )}
    </Panel>
  )
}
