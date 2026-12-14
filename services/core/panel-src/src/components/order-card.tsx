// Light dashboard card for an order: frame, status, title, progress.
import type { ReactNode } from 'react'
import { MessageSquare, Play, Clock3, GalleryHorizontalEnd, Layers, Star } from 'lucide-react'
import { StatusChip } from './status-chip'
import { PickBox, type CardPick } from './selection'
import { SlugCopy } from './slug-copy'
import { when } from '@/lib/format'
import { plural } from '@/lib/groups'
import { cn } from '@/lib/utils'
import type { OrderItem, OrderState } from '@/lib/types'

function Card({ href, thumb, state, created, title, sub, note, attention, done, total, playable, badge, star, pick, slug }: {
  href: string; thumb?: string | null; state: OrderState; created: string; title: string; sub: ReactNode; note: string
  attention?: boolean; done: number; total: number; playable?: boolean; badge?: ReactNode; star?: string; pick?: CardPick
  slug?: string
}) {
  // While picking, a click on the card picks it (Ctrl/Cmd+click still opens it in a new tab).
  return (
    <div className="group relative">
    <a href={href} onClick={e => { if (pick?.active && !e.ctrlKey && !e.metaKey) { e.preventDefault(); pick.toggle(e.shiftKey) } }}
      className={cn('flex gap-4 rounded-xl border bg-white p-3 shadow-sm transition hover:shadow-md',
        pick?.on ? 'border-blue-500 ring-2 ring-blue-500/25' : 'border-gray-200 hover:border-gray-300')}>
      <div className="relative w-[96px] shrink-0 aspect-[4/5] overflow-hidden rounded-lg bg-gray-100 grid place-items-center">
        {thumb ? <img src={thumb} alt="" loading="lazy" className="absolute inset-0 h-full w-full object-cover" /> : <GalleryHorizontalEnd className="size-6 text-gray-300" />}
        {star && <div title={star} className="absolute top-1.5 left-1.5 flex size-6 items-center justify-center rounded-full bg-white/95 shadow"><Star className="size-3.5 fill-amber-400 text-amber-500" /></div>}
        {playable && <div className="absolute bottom-1.5 right-1.5 flex size-6 items-center justify-center rounded-full bg-white/90 shadow"><Play className="size-3 fill-gray-900 text-gray-900" /></div>}
      </div>
      <div className="flex min-w-0 flex-1 flex-col py-0.5">
        <div className="flex items-center justify-between gap-2">
          <span className="flex min-w-0 items-center gap-1.5"><StatusChip state={state} />{badge}</span>
          <span className="text-xs text-gray-400 inline-flex items-center gap-1 whitespace-nowrap"><Clock3 className="size-3" />{when(created)}</span>
        </div>
        <h3 className="mt-2 text-sm font-semibold text-gray-900 leading-snug line-clamp-2">{title}</h3>
        <p className="text-xs text-gray-500 truncate mt-0.5">{sub}</p>
        {slug && <SlugCopy slug={slug} className="mt-0.5 self-start" />}
        <div className="mt-auto pt-2">
          <div className="flex justify-between text-xs text-gray-500 mb-1">
            <span className={`truncate inline-flex items-center gap-1 ${attention ? 'text-amber-600' : ''}`}>{attention && <MessageSquare className="size-3" />}{note}</span>
            <span className="tabular-nums shrink-0 ms-2">{done}/{total}</span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-gray-100">
            <div className={`h-full rounded-full ${state === 'completed' ? 'bg-emerald-500' : 'bg-blue-500'}`} style={{ width: `${(done / Math.max(total, 1)) * 100}%` }} />
          </div>
        </div>
      </div>
    </a>
    {pick && <PickBox pick={pick} className="absolute top-[19px] left-[79px]" />}
    </div>
  )
}

const note = (o: OrderItem) =>
  o.question ? 'Агент ждёт вашего ответа'
    : o.state === 'queued' && o.queue_position ? `Очередь: ${o.queue_position}-й`
    : o.state === 'waiting_limit' && o.limit_resume_after ? `Продолжит после ${when(o.limit_resume_after)}`
    : o.state === 'completed' ? (o.versions ? `Видео: ${o.versions}` : 'Готово')
    : o.live?.mode === 'stalled' ? `Похоже, завис: ${o.current}` : o.current

// more — the donor's other orders (reruns, probes) folded into this card; the order page lists them all.
const ENGINE_BADGE: Record<string, [string, string]> = {
  'claude-strong': ['Claude ↑', 'Агенты на Claude — посильнее'], 'claude-light': ['Claude ↓', 'Агенты на Claude — полегче'],
  'skill-claude': ['GPT + Claude', 'Сценарий GPT, графика Claude по скилу'],
  'studio-claude': ['Студия', 'Сценарий GPT, графика студии на Claude'] }

export function OrderCard({ o, more = 0, pick }: { o: OrderItem; more?: number; pick?: CardPick }) {
  const engine = o.engine ? ENGINE_BADGE[o.engine] : undefined
  const versions = more > 0 && (
    <span title={o.main ? 'Показана основная версия — остальные на странице заказа' : 'Показана последняя версия — остальные на странице заказа'}
      className="inline-flex items-center gap-1 rounded-md bg-gray-100 px-2 py-0.5 text-[11px] font-medium text-gray-600 whitespace-nowrap">
      <Layers className="size-3" />{more + 1} {plural(more + 1, 'версия', 'версии', 'версий')}
    </span>
  )
  const badge = <>{versions}{engine && <span title={engine[1]}
    className="inline-flex items-center rounded-md bg-orange-50 px-2 py-0.5 text-[11px] font-medium text-orange-700 whitespace-nowrap">{engine[0]}</span>}</>
  return <Card href={`#/own-broll/${o.slug}`} thumb={o.thumb?.url} state={o.state} created={o.created_at} title={o.title} sub={o.author}
    note={note(o)} attention={!!o.question} done={o.progress.done} total={o.progress.total} playable={o.state === 'completed'} badge={badge}
    star={o.rating != null && o.rating >= 9 ? `Ваша оценка: ${o.rating}/10` : undefined} pick={pick} slug={o.slug} />
}

export interface CarouselItem {
  slug: string; state: OrderState; title: string; author: string | null; created_at: string; current: string; note: string
  progress: { done: number; total: number }; thumb: string | null; slides: number | null; duration: number | null; donor_slides: number | null
  likes: number | null; comments: number | null; donor_kind: string; trashed: boolean
}
export const donorLine = (c: Pick<CarouselItem, 'duration' | 'author' | 'donor_slides'>) =>
  c.author === 'Свой текст' ? c.author : c.duration ? `ролик${c.author ? ' @' + c.author : ''} · ${Math.round(c.duration)} с` : `@${c.author || ''} · ${c.donor_slides || '?'} слайдов`

export function CarouselCard({ c, pick }: { c: CarouselItem; pick?: CardPick }) {
  const sub = <>Донор: {donorLine(c)}{c.likes != null && ` · ${c.likes} ♥`}</>
  return <Card href={`#/carousels/${c.slug}`} thumb={c.thumb} state={c.state} created={c.created_at} title={c.title} sub={sub}
    note={c.state === 'completed' ? `${c.slides || ''} слайдов · ${c.note || 'готово'}` : c.current} done={c.progress.done} total={c.progress.total} pick={pick} />
}
