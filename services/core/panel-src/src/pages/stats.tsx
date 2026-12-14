// Owner 2026-10-19: «отдельное окно статистика … по каждому аккаунту (каждый акк можно выбрать), а там по нему вся
// статистика со всеми параметрами». Data: network/channel_stats.py (net channels, hourly at :30 МСК) through
// controlroom/network/stats_view.py. Charts are hand-made SVG (no chart library in the panel), one series each.
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { AlertTriangle, ArrowDown, ArrowUp, ExternalLink, Loader2, Minus, RefreshCw, Users } from 'lucide-react'
import { usePoll } from '@/lib/hooks'
import { api } from '@/lib/api'
import { Loading, PageHeader, Panel, Rows } from '@/components/page'
import { FilterTabs } from '@/components/filter-tabs'
import { StatsDates, rangeTitle, type StatsRange } from '@/components/stats-dates'
import { EmptyState } from '@/components/empty-state'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { cn } from '@/lib/utils'
import { Button } from '@/components/ui/button'

type Metrics = Record<string, number | undefined>
interface Platform { enabled: boolean; username?: string | null; name?: string | null; followers?: number | null; follows?: number | null; posts?: number | null; followers_week?: number | null; ok_at?: string | null; error?: string | null; error_at?: string | null }
type PlatformName = 'instagram' | 'youtube'
interface YouTubePlatform {
  enabled: boolean; handle?: string | null; channel_id?: string | null; url?: string | null; name?: string | null; picture?: string | null
  subscribers?: number | null; hidden_subscribers?: boolean; posts?: number | null; views?: number | null
  ok_at?: string | null; error?: string | null; error_at?: string | null; analytics_status?: string | null; analytics_error?: string | null
  available_through?: string | null; uploads_complete?: boolean
}
interface StatsAccount { id: string; nick?: string; title?: string; status?: string; picture?: string | null; instagram: Platform; youtube: YouTubePlatform }
interface Release { id: string; kind?: string; order_mode?: string | null; order_slug?: string | null; topic?: string | null; donor_url?: string | null }
interface Media {
  media_id: string; kind: string; trial?: boolean; permalink?: string | null; caption?: string; published_at?: string | null; thumb?: string | null
  likes?: number | null; comments?: number | null; duration?: number | null; metrics: Metrics; metrics_at?: string | null
  analytics_at?: string | null; data_at?: string | null
  analytics_period?: { start: string; end: string } | null
  privacy_status?: 'public' | 'unlisted' | 'private' | null
  funnel?: Record<string, number | string> | null; deleted: boolean; release?: Release | null
}
interface DayRow { day: string; final: boolean; [k: string]: any }
interface FollowerRow { day: string; at: string; followers?: number; follows?: number; posts?: number }
interface GrowthPoint { x: number; y: number; at?: string }
interface Growth { media_id: string; name: string; kind: string; trial?: boolean; published_at?: string; points: GrowthPoint[] }
interface AccountStats extends StatsRange {
  today: string; account: StatsAccount; days: DayRow[]; followers: FollowerRow[]; media: Media[]; growth?: Growth[]
  demographics: Record<string, Record<string, number>> | null; funnel_total: Record<string, number>
  platform?: PlatformName; timezone?: string; available_through?: string | null
  audience?: Record<string, YouTubeAudience> | null; audience_at?: string | null
  view_scope_since?: string
  hidden_before?: { since: string; count: number } | null
}
interface YouTubeAudience {
  start: string; end: string; errors?: Record<string, string>
  traffic?: Record<string, number>; country?: Record<string, number>; subscribed?: Record<string, number>
  device?: Record<string, number>; content_type?: Record<string, number>; age?: Record<string, number>; gender?: Record<string, number>
}
interface Retention {
  status: 'pending' | 'ready' | 'empty' | 'error' | 'unavailable'
  points: { elapsed_ratio: number; watch_ratio: number; relative_performance?: number | null }[]
  period?: { start: string; end: string } | null
  attempt_at?: string | null; ok_at?: string | null; error?: string | null; stale?: boolean
}
interface YouTubeHistory {
  media_id: string
  points: { at: string; age_hours: number; views?: number }[]
  retention?: Retention
}

// ---------- formatting ----------
const nf = new Intl.NumberFormat('ru-RU')
const num = (v?: number | null) => typeof v === 'number' && Number.isFinite(v) ? nf.format(v) : '—'
const compact = (v: number) => Math.abs(v) >= 1e6 ? `${(v / 1e6).toFixed(1).replace('.', ',')} млн` : Math.abs(v) >= 1e4 ? `${Math.round(v / 1e3)} тыс.` : nf.format(Math.round(v * 10) / 10)
const mskDay = (v?: string | null, year = false) => v ? new Date(v.length === 10 ? v + 'T12:00:00+03:00' : v).toLocaleDateString('ru-RU', { timeZone: 'Europe/Moscow', day: 'numeric', month: 'short', ...(year ? { year: 'numeric' } : {}) }) : '—'
const mskTime = (v?: string | null) => v ? new Date(v).toLocaleString('ru-RU', { timeZone: 'Europe/Moscow', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—'
const seconds = (ms?: number) => typeof ms === 'number' ? `${(ms / 1000).toFixed(1).replace('.', ',')} с` : '—'
const percent = (a?: number, b?: number) => typeof a === 'number' && typeof b === 'number' && b > 0 ? `${(a / b * 100).toFixed(1).replace('.', ',')}%` : '—'
const safe = (v?: string | null) => { try { const u = new URL(v || ''); return ['http:', 'https:'].includes(u.protocol) ? u.href : '' } catch { return '' } }
const share = (part?: number, whole?: number | null) => typeof part === 'number' && typeof whole === 'number' && whole > 0 ? Math.round(part / whole * 100) : null
// Owner 19.10: «досмотр рилса … 8,8 с / 45 %» — average watch time and its share of the video length.
const watch = (m: Media) => {
  if (typeof m.metrics.avg_watch_ms !== 'number') return '—'
  const p = share(m.metrics.avg_watch_ms / 1000, m.duration)
  return p == null ? seconds(m.metrics.avg_watch_ms) : `${seconds(m.metrics.avg_watch_ms)} / ${p}%`
}
const skip = (m: Media) => typeof m.metrics.skip_rate === 'number' ? `${String(Math.round(m.metrics.skip_rate * 10) / 10).replace('.', ',')}%` : '—'
const KIND: Record<string, string> ={ reels: 'Reels', carousel: 'Карусель', photo: 'Фото', video: 'Видео', post: 'Пост' }

const POST_METRICS: [string, string, (m: Media) => string][] = [
  ['views', 'Просмотры', m => num(m.metrics.views)],
  ['reach', 'Охват — уникальные аккаунты', m => num(m.metrics.reach)],
  ['likes', 'Лайки', m => num(m.metrics.likes ?? m.likes)],
  ['comments', 'Комментарии', m => num(m.metrics.comments ?? m.comments)],
  ['saves', 'Сохранения', m => num(m.metrics.saves)],
  ['shares', 'Репосты', m => num(m.metrics.shares)],
  ['total_interactions', 'Взаимодействия — всего', m => num(m.metrics.total_interactions)],
  ['er', 'Вовлечённость — взаимодействия / охват', m => percent(m.metrics.total_interactions, m.metrics.reach)],
  ['follows', 'Подписались после поста', m => num(m.metrics.follows)],
  ['profile_visits', 'Перешли в профиль', m => num(m.metrics.profile_visits)],
  ['profile_activity', 'Действия в профиле', m => num(m.metrics.profile_activity)],
  ['duration', 'Длина ролика', m => typeof m.duration === 'number' ? `${m.duration.toFixed(1).replace('.', ',')} с` : '—'],
  ['avg_watch_ms', 'Досмотр — среднее время / доля ролика', watch],
  ['skip_rate', 'Пролистали в первые 3 секунды', skip],
  ['watch_total_ms', 'Общее время просмотра', m => typeof m.metrics.watch_total_ms === 'number' ? `${num(Math.round(m.metrics.watch_total_ms / 60000))} мин` : '—'],
]
const DAY_METRICS: [string, string][] = [
  ['views', 'Просмотры'], ['reach', 'Охват'], ['accounts_engaged', 'Вовлечённые аккаунты'], ['total_interactions', 'Взаимодействия'],
  ['likes', 'Лайки'], ['comments', 'Комментарии'], ['saves', 'Сохранения'], ['shares', 'Репосты'], ['replies', 'Ответы на истории'],
  ['profile_views', 'Посещения профиля'], ['profile_links_taps', 'Нажатия кнопок профиля'], ['website_clicks', 'Переходы по ссылке в профиле'],
]
const label = (key: string) => DAY_METRICS.find(([k]) => k === key)?.[1] || key

// ---------- chart helpers (one series, hairline grid, 2px line, ≤24px columns with 4px rounded caps) ----------
const INK = { line: '#2a78d6', wash: 'rgba(42,120,214,0.10)', grid: '#e1e0d9', axis: '#c3c2b7', muted: '#898781', surface: '#ffffff' }

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

function niceTicks(lo: number, hi: number, count = 4) {
  if (!(hi > lo)) hi = lo + 1
  const raw = (hi - lo) / count
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = Math.max(1, [1, 2, 5, 10].map(m => m * mag).find(s => s >= raw) || raw)  // counts: whole steps only
  const start = Math.floor(lo / step) * step, end = Math.ceil(hi / step) * step
  const out: number[] = []
  for (let v = start; v <= end + step / 2; v += step) out.push(Math.round(v * 100) / 100)
  return out
}

function Tooltip({ x, y, width, children }: { x: number; y: number; width: number; children: ReactNode }) {
  const left = Math.min(Math.max(x, 70), Math.max(70, width - 70))
  return (
    <div className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border border-gray-200 bg-white px-2.5 py-1.5 text-xs shadow-md whitespace-nowrap" style={{ left, top: y - 10 }}>
      {children}
    </div>
  )
}

const PAD = { top: 12, right: 12, bottom: 26, left: 44 }

function LineChart({ points, height = 220, format = num, xLabel, minY, maxY, axisFormat = compact, ariaLabel = 'График' }: { points: { x: number; y: number; label: string }[]; height?: number; format?: (v: number) => string; xLabel?: (x: number) => string; minY?: number; maxY?: number; axisFormat?: (v: number) => string; ariaLabel?: string }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)
  if (!points.length) return <div ref={ref} style={{ height }} />
  const ys = points.map(p => p.y)
  const floor = minY ?? (Math.max(...ys) < 20 ? 0 : Math.min(...ys))  // small counts from zero, big ones zoomed to their range
  const ticks = niceTicks(floor, Math.max(...ys, floor + 1, maxY ?? floor + 1))
  const lo = ticks[0], hi = ticks[ticks.length - 1]
  const xs = points.map(p => p.x)
  const x0 = Math.min(...xs), x1 = Math.max(...xs)
  const w = Math.max(width - PAD.left - PAD.right, 10), h = height - PAD.top - PAD.bottom
  const sx = (x: number) => PAD.left + (x1 > x0 ? (x - x0) / (x1 - x0) * w : w / 2)
  const sy = (y: number) => PAD.top + h - (hi > lo ? (y - lo) / (hi - lo) * h : 0)
  const path = points.map((p, i) => `${i ? 'L' : 'M'}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join('')
  const area = points.length > 1 ? `${path}L${sx(x1).toFixed(1)},${sy(lo)}L${sx(x0).toFixed(1)},${sy(lo)}Z` : ''
  const labelsAt = points.length <= 3 ? points.map((_, i) => i) : [0, Math.floor((points.length - 1) / 2), points.length - 1]
  const move = (e: React.MouseEvent<SVGRectElement>) => {
    const box = e.currentTarget.getBoundingClientRect(), px = e.clientX - box.left + PAD.left
    let best = 0
    points.forEach((p, i) => { if (Math.abs(sx(p.x) - px) < Math.abs(sx(points[best].x) - px)) best = i })
    setHover(best)
  }
  const last = points[points.length - 1]
  return (
    <div ref={ref} className="relative w-full" style={{ height }}>
      {width > 0 && points.length > 0 && (
        <svg width={width} height={height} role="img" aria-label={ariaLabel}>
          {ticks.map(t => (
            <g key={t}>
              <line x1={PAD.left} x2={width - PAD.right} y1={sy(t)} y2={sy(t)} stroke={t === lo ? INK.axis : INK.grid} strokeWidth={1} />
              <text x={PAD.left - 8} y={sy(t)} dy="0.32em" textAnchor="end" fontSize={11} fill={INK.muted} style={{ fontVariantNumeric: 'tabular-nums' }}>{axisFormat(t)}</text>
            </g>
          ))}
          {labelsAt.map(i => (
            <text key={i} x={sx(points[i].x)} y={height - 6} fontSize={11} fill={INK.muted} textAnchor={points.length === 1 ? 'middle' : i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle'}>{xLabel ? xLabel(points[i].x) : points[i].label}</text>
          ))}
          {area && <path d={area} fill={INK.wash} />}
          <path d={path} fill="none" stroke={INK.line} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {hover != null && <line x1={sx(points[hover].x)} x2={sx(points[hover].x)} y1={PAD.top} y2={PAD.top + h} stroke={INK.axis} strokeWidth={1} />}
          {(hover != null ? [points[hover]] : [last]).map((p, i) => (
            <circle key={i} cx={sx(p.x)} cy={sy(p.y)} r={4} fill={INK.line} stroke={INK.surface} strokeWidth={2} />
          ))}
          <rect x={PAD.left} y={PAD.top} width={w} height={h} fill="transparent" onMouseMove={move} onMouseLeave={() => setHover(null)} />
        </svg>
      )}
      {hover != null && width > 0 && (
        <Tooltip x={sx(points[hover].x)} y={sy(points[hover].y)} width={width}>
          <span className="text-gray-500">{points[hover].label}</span> · <b className="text-gray-900">{format(points[hover].y)}</b>
        </Tooltip>
      )}
    </div>
  )
}

// ---------- views since publication (owner 19.10: «кривую … кол-во просмотров с момента публикации») ----------
// Categorical slots in fixed order (dataviz reference palette, adjacent pairs validated); one per post, never cycled.
const SLOTS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4']
const GAP_HOURS = 1.5   // a first measurement later than this: the stretch from the release is drawn dashed
const plural = (n: number, one: string, few: string, many: string) =>
  n % 10 === 1 && n % 100 !== 11 ? one : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? few : many
const ageText = (h: number) => h < 1 ? `${Math.max(1, Math.round(h * 60))} мин` : h < 48 ? `${Math.round(h)} ч` : `${String(Math.round(h / 24 * 10) / 10).replace('.', ',')} дн.`
function hourTicks(max: number) {
  const step = [1, 2, 3, 6, 12, 24, 48, 72, 168, 336, 720].find(s => max / s <= 6) || Math.ceil(max / 6)
  const out: number[] = []
  for (let v = 0; v <= max + 1e-6; v += step) out.push(v)
  return out
}

function GrowthChart({ series, maxHours, height = 240 }: { series: (Growth & { color: string })[]; maxHours?: number; height?: number }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)
  const lines = series.map(s => ({ ...s, pts: s.points.filter(p => maxHours == null || p.x <= maxHours) }))
  const lastX = Math.max(1, ...lines.flatMap(l => l.pts.map(p => p.x)))
  const xMax = maxHours ?? lastX
  const ticks = niceTicks(0, Math.max(1, ...lines.flatMap(l => l.pts.map(p => p.y))))
  const hi = ticks[ticks.length - 1]
  const w = Math.max(width - PAD.left - PAD.right, 10), h = height - PAD.top - PAD.bottom
  const sx = (x: number) => PAD.left + Math.min(x, xMax) / xMax * w
  const sy = (y: number) => PAD.top + h - y / hi * h
  const move = (e: React.MouseEvent<SVGRectElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    setHover(Math.max(0, Math.min(xMax, (e.clientX - box.left) / box.width * xMax)))
  }
  // the measurement nearest to the hovered hour, per post (only inside the measured range)
  const near = hover == null ? [] : lines.map(l => {
    const inRange = l.pts.length && hover <= l.pts[l.pts.length - 1].x + xMax * 0.03
    const p = inRange ? l.pts.reduce((a, b) => Math.abs(b.x - hover) < Math.abs(a.x - hover) ? b : a) : null
    return p ? { line: l, p } : null
  }).filter(Boolean) as { line: typeof lines[number]; p: GrowthPoint }[]
  return (
    <div ref={ref} className="relative w-full" style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label="Просмотры с момента публикации">
          {ticks.map(t => (
            <g key={t}>
              <line x1={PAD.left} x2={width - PAD.right} y1={sy(t)} y2={sy(t)} stroke={t === 0 ? INK.axis : INK.grid} strokeWidth={1} />
              <text x={PAD.left - 8} y={sy(t)} dy="0.32em" textAnchor="end" fontSize={11} fill={INK.muted} style={{ fontVariantNumeric: 'tabular-nums' }}>{compact(t)}</text>
            </g>
          ))}
          {hourTicks(xMax).map((t, i, all) => (
            <text key={t} x={sx(t)} y={height - 6} fontSize={11} fill={INK.muted} textAnchor={i === 0 ? 'start' : i === all.length - 1 && t >= xMax - 1e-6 ? 'end' : 'middle'}>{t === 0 ? 'выход' : ageText(t)}</text>
          ))}
          {lines.map(l => {
            if (!l.pts.length) return null
            const first = l.pts[0]
            const solid = (first.x <= GAP_HOURS ? [{ x: 0, y: 0 }, ...l.pts] : l.pts)
              .map((p, i) => `${i ? 'L' : 'M'}${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join('')
            const end = l.pts[l.pts.length - 1]
            return (
              <g key={l.media_id}>
                {first.x > GAP_HOURS && <line x1={sx(0)} y1={sy(0)} x2={sx(first.x)} y2={sy(first.y)} stroke={l.color} strokeWidth={1.5} strokeDasharray="4 4" opacity={0.7} />}
                <path d={solid} fill="none" stroke={l.color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                {(maxHours == null || end.x <= maxHours) && <circle cx={sx(end.x)} cy={sy(end.y)} r={4} fill={l.color} stroke={INK.surface} strokeWidth={2} />}
              </g>
            )
          })}
          {hover != null && <line x1={sx(hover)} x2={sx(hover)} y1={PAD.top} y2={PAD.top + h} stroke={INK.axis} strokeWidth={1} />}
          {near.map(({ line, p }) => <circle key={line.media_id} cx={sx(p.x)} cy={sy(p.y)} r={4} fill={line.color} stroke={INK.surface} strokeWidth={2} />)}
          <rect x={PAD.left} y={PAD.top} width={w} height={h} fill="transparent" onMouseMove={move} onMouseLeave={() => setHover(null)} />
        </svg>
      )}
      {hover != null && near.length > 0 && width > 0 && (
        <Tooltip x={sx(hover)} y={PAD.top + 8} width={width}>
          <div className="space-y-0.5">
            {near.map(({ line, p }) => (
              <div key={line.media_id} className="flex items-center gap-1.5">
                {series.length > 1 && <span className="inline-block size-2 rounded-full" style={{ backgroundColor: line.color }} />}
                <span className="text-gray-500">через {ageText(p.x)}{p.at ? ` · ${mskTime(p.at)}` : ''}</span>
                <b className="text-gray-900">{num(p.y)}</b>
              </div>
            ))}
          </div>
        </Tooltip>
      )}
    </div>
  )
}

const RANGES = [{ id: '24', label: 'Сутки' }, { id: '72', label: '3 дня' }, { id: '168', label: 'Неделя' }, { id: 'all', label: 'Всё время' }] as const
type Range = typeof RANGES[number]['id']

function GrowthPanel({ growth, media, onOpen }: { growth: Growth[]; media: Media[]; onOpen: (m: Media) => void }) {
  // open on the shortest range that holds every measurement
  const [range, setRange] = useState<Range>(() => {
    const last = Math.max(0, ...growth.flatMap(g => g.points.map(p => p.x)))
    return last <= 24 ? '24' : last <= 72 ? '72' : last <= 168 ? '168' : 'all'
  })
  const series = growth.map((g, i) => ({ ...g, color: SLOTS[i % SLOTS.length] }))
  const late = series.some(s => s.points.length && s.points[0].x > GAP_HOURS)
  return (
    <Panel title="Просмотры с момента публикации" className="mb-6"
      description={`Последние ${series.length} ${plural(series.length, 'пост', 'поста', 'постов')} · первые 6 ч замер каждые 15 мин${late ? ' · пунктир — до первого замера' : ''}`}
      actions={<div className="shrink-0"><FilterTabs tabs={RANGES.map(r => ({ id: r.id, label: r.label }))} value={range} onChange={setRange} /></div>}>
      {series.some(s => s.points.length) ? (
        <>
          <GrowthChart series={series} maxHours={range === 'all' ? undefined : Number(range)} height={260} />
          <ul className="mt-3 flex flex-wrap gap-x-5 gap-y-2 text-sm">
            {series.map(s => {
              const m = media.find(x => x.media_id === s.media_id)
              const last = s.points[s.points.length - 1]
              return (
                <li key={s.media_id}>
                  <button onClick={() => m && onOpen(m)} className="flex max-w-[360px] items-center gap-2 text-left hover:text-blue-700">
                    <span className="inline-block h-0.5 w-4 shrink-0 rounded-full" style={{ backgroundColor: s.color }} />
                    <span className={cn('shrink-0 text-xs', s.trial ? 'font-medium text-violet-700' : 'text-gray-500')}>{s.trial ? 'Пробный рилс' : (KIND[s.kind] || 'Пост')} {mskDay(s.published_at)}</span>
                    <span className="truncate text-gray-800">{s.name}</span>
                    <b className="shrink-0 tabular-nums text-gray-900">{last ? num(last.y) : '—'}</b>
                  </button>
                </li>
              )
            })}
          </ul>
        </>
      ) : <p className="text-sm text-gray-400">Замеров пока нет — кривые появятся после первого сбора.</p>}
    </Panel>
  )
}

function ColumnChart({ bars, height = 220, format = num }: { bars: { key: string; label: string; value: number | null }[]; height?: number; format?: (v: number) => string }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const [hover, setHover] = useState<number | null>(null)
  const values = bars.map(b => b.value ?? 0)
  const ticks = niceTicks(0, Math.max(...values, 1))
  const hi = ticks[ticks.length - 1]
  const w = Math.max(width - PAD.left - PAD.right, 10), h = height - PAD.top - PAD.bottom
  const band = w / Math.max(bars.length, 1)
  const thick = Math.max(2, Math.min(24, band * 0.62))
  const sy = (y: number) => PAD.top + h - y / hi * h
  const every = Math.max(1, Math.ceil(bars.length / Math.max(2, Math.floor(w / 64))))
  const column = (x: number, top: number, bw: number) => {
    const bh = PAD.top + h - top, r = Math.min(4, bh, bw / 2)
    if (bh <= 0) return ''
    return `M${x},${PAD.top + h}V${top + r}Q${x},${top} ${x + r},${top}H${x + bw - r}Q${x + bw},${top} ${x + bw},${top + r}V${PAD.top + h}Z`
  }
  return (
    <div ref={ref} className="relative w-full" style={{ height }}>
      {width > 0 && (
        <svg width={width} height={height} role="img" aria-label="Столбцы по дням">
          {ticks.map(t => (
            <g key={t}>
              <line x1={PAD.left} x2={width - PAD.right} y1={sy(t)} y2={sy(t)} stroke={t === 0 ? INK.axis : INK.grid} strokeWidth={1} />
              <text x={PAD.left - 8} y={sy(t)} dy="0.32em" textAnchor="end" fontSize={11} fill={INK.muted} style={{ fontVariantNumeric: 'tabular-nums' }}>{compact(t)}</text>
            </g>
          ))}
          {bars.map((b, i) => {
            const x = PAD.left + band * i + (band - thick) / 2
            return (
              <g key={b.key} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
                <rect x={PAD.left + band * i} y={PAD.top} width={band} height={h} fill={hover === i ? 'rgba(42,120,214,0.06)' : 'transparent'} />
                {b.value != null && b.value > 0 && <path d={column(x, sy(b.value), thick)} fill={INK.line} />}
                {((i % every === 0 && bars.length - 1 - i >= every * 0.7) || i === bars.length - 1) && (
                  <text x={PAD.left + band * i + band / 2} y={height - 6} fontSize={11} fill={INK.muted} textAnchor="middle">{b.label}</text>
                )}
              </g>
            )
          })}
        </svg>
      )}
      {hover != null && width > 0 && (
        <Tooltip x={PAD.left + band * hover + band / 2} y={sy(bars[hover].value ?? 0)} width={width}>
          <span className="text-gray-500">{bars[hover].label}</span> · <b className="text-gray-900">{bars[hover].value == null ? 'нет данных' : format(bars[hover].value!)}</b>
        </Tooltip>
      )}
    </div>
  )
}

// ---------- pieces ----------
function Tile({ label, value, delta, hint, note }: { label: string; value: string; delta?: number | null; hint?: string; note?: string }) {
  const Icon = delta == null ? null : delta > 0 ? ArrowUp : delta < 0 ? ArrowDown : Minus
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <p className="text-sm text-gray-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold text-gray-900">{value}</p>
      {Icon && <p className={cn('mt-0.5 inline-flex items-center gap-1 text-xs font-medium', delta! > 0 ? 'text-green-700' : delta! < 0 ? 'text-red-600' : 'text-gray-500')}><Icon className="size-3" />{delta! > 0 ? '+' : ''}{num(delta)}{hint ? <span className="font-normal text-gray-400"> {hint}</span> : null}</p>}
      {!Icon && hint && <p className="mt-0.5 text-xs text-gray-400">{hint}</p>}
      {note && <p className="mt-0.5 text-xs text-gray-400">{note}</p>}
    </div>
  )
}

function Avatar({ acc, platform = 'instagram', size = 'size-9' }: { acc: StatsAccount; platform?: PlatformName; size?: string }) {
  const identity = platform === 'youtube' ? acc.youtube.handle || acc.youtube.name : acc.instagram.username
  const text = (identity || acc.nick || acc.id).replace(/^@/, '').slice(0, 2).toUpperCase()
  const picture = platform === 'youtube' ? acc.youtube.picture : acc.picture
  return picture
    ? <img src={picture} alt="" className={cn(size, 'shrink-0 rounded-full object-cover bg-gray-100')} />
    : <span className={cn(size, 'grid shrink-0 place-items-center rounded-full bg-blue-50 text-xs font-semibold text-blue-700')}>{text}</span>
}

const channelPlatforms = (a: StatsAccount): PlatformName[] => {
  const platforms: PlatformName[] = []
  if (a.instagram.enabled || a.instagram.username) platforms.push('instagram')
  if (a.youtube.enabled || a.youtube.handle) platforms.push('youtube')
  return platforms.length ? platforms : ['instagram']
}

// owner 26.10: «условно Алиса — два аккаунта, закреплённые за ней, Вера — два аккаунта…» — one card per heroine
// (account card), her Instagram and YouTube inside it
const heroineName = (a: StatsAccount) => (a.title || '').split(' — ')[0].trim() || a.nick || a.id

const PLATFORM_BADGE: Record<PlatformName, { label: string; cls: string }> = {
  instagram: { label: 'Instagram', cls: 'bg-gradient-to-br from-amber-400 via-pink-500 to-purple-600' },
  youtube: { label: 'YouTube', cls: 'bg-red-600' },
}

function Picker({ accounts, current, platform }: { accounts: StatsAccount[]; current: string; platform: PlatformName }) {
  return (
    <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
      {accounts.map(a => {
        const mine = a.id === current
        const total = [a.instagram.enabled ? a.instagram.followers : null, a.youtube.enabled ? a.youtube.subscribers : null]
          .reduce<number>((s, v) => s + (typeof v === 'number' ? v : 0), 0)
        return (
          <div key={a.id} className={cn('rounded-2xl border bg-white p-4 shadow-sm transition', mine ? 'border-blue-500 ring-2 ring-blue-100' : 'border-gray-200')}>
            <div className="mb-3 flex items-center gap-3">
              <Avatar acc={a} size="size-12" />
              <span className="min-w-0">
                <span className="block truncate text-base font-semibold text-gray-900">{heroineName(a)}</span>
                <span className="block text-xs text-gray-500">{num(total)} подписчиков всего</span>
              </span>
            </div>
            <div className="space-y-2">
              {(['instagram', 'youtube'] as PlatformName[]).map(p => {
                const channel = p === 'youtube' ? a.youtube : a.instagram
                const identity = p === 'youtube' ? a.youtube.handle : a.instagram.username
                const followers = p === 'youtube' ? a.youtube.subscribers : a.instagram.followers
                const on = mine && p === platform
                const badge = PLATFORM_BADGE[p]
                const body = (
                  <>
                    <span className={cn('grid size-7 shrink-0 place-items-center rounded-lg text-[10px] font-bold text-white', badge.cls)}>{p === 'youtube' ? 'YT' : 'IG'}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-medium text-gray-900">{identity ? '@' + identity.replace(/^@/, '') : badge.label}</span>
                      <span className="block text-xs text-gray-500">
                        {badge.label} · {channel.enabled ? (followers != null ? `${num(followers)} подп.` : 'подключён') : 'не подключён'}
                        {channel.error ? <span className="text-red-600"> · ошибка</span> : null}
                      </span>
                    </span>
                  </>
                )
                return channel.enabled || identity
                  ? <a key={p} href={`#/stats/${a.id}/${p}`} aria-current={on ? 'page' : undefined}
                      className={cn('flex items-center gap-2.5 rounded-xl border px-3 py-2 transition', on ? 'border-blue-500 bg-blue-50' : 'border-gray-100 bg-gray-50 hover:border-gray-300')}>{body}</a>
                  : <div key={p} className="flex items-center gap-2.5 rounded-xl border border-dashed border-gray-200 px-3 py-2 opacity-60">{body}</div>
              })}
            </div>
          </div>
        )
      })}
    </div>
  )
}

const funnelOf = (f?: Record<string, number | string> | null) => {
  const n = (k: string) => typeof f?.[k] === 'number' ? (f[k] as number) : 0
  return { words: n('comments') + n('dm_words'), tapped: n('tapped'), bot: n('bot_started'), got: n('got_links') + n('bot_delivered'), clicked: n('clicked') }
}

function Funnel({ f }: { f: ReturnType<typeof funnelOf> }) {
  const steps: [string, number][] = [['Написали кодовое слово', f.words], ['Нажали кнопку в директе', f.tapped], ['Открыли Телеграм-бота', f.bot], ['Получили подарок', f.got], ['Перешли по ссылкам', f.clicked]]
  const top = Math.max(f.words, 1)
  return (
    <ol className="space-y-2.5">
      {steps.map(([name, value]) => (
        <li key={name}>
          <div className="flex items-baseline justify-between text-sm"><span className="text-gray-600">{name}</span><span className="font-medium tabular-nums text-gray-900">{num(value)}</span></div>
          <div className="mt-1 h-2 rounded-full bg-blue-50"><div className="h-2 rounded-full bg-[#2a78d6]" style={{ width: `${Math.min(100, value / top * 100)}%` }} /></div>
        </li>
      ))}
    </ol>
  )
}

function Bars({ title, data, limit = 8, label, format = num }: { title: string; data: Record<string, number>; limit?: number; label?: (k: string) => string; format?: (v: number) => string }) {
  const rows = Object.entries(data).sort((a, b) => b[1] - a[1]).slice(0, limit)
  const top = Math.max(...rows.map(r => r[1]), 1)
  const names: Record<string, string> = { F: 'Женщины', M: 'Мужчины', U: 'Не указан' }
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-gray-500">{title}</h3>
      <ul className="space-y-1.5">
        {rows.map(([k, v]) => (
          <li key={k} className="grid grid-cols-[minmax(0,9rem)_minmax(2rem,1fr)_minmax(3rem,auto)] items-center gap-2 text-sm">
            <span className="truncate text-gray-600" title={label ? label(k) : names[k] || k}>{label ? label(k) : names[k] || k}</span>
            <span className="h-2 rounded-full bg-blue-50"><span className="block h-2 rounded-full bg-[#2a78d6]" style={{ width: `${v / top * 100}%` }} /></span>
            <span className="whitespace-nowrap text-right tabular-nums text-gray-900">{format(v)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

// ---------- post card ----------
function PostSheet({ media, onClose }: { media: Media | null; onClose: () => void }) {
  const [history, setHistory] = useState<{ at: string; age_hours: number; views?: number; reach?: number }[] | null>(null)
  useEffect(() => {
    setHistory(null)
    if (!media) return
    let alive = true
    api<{ points: any[] }>(`/network/stats/media/${media.media_id}`).then(r => { if (alive) setHistory(r.points || []) }).catch(() => { if (alive) setHistory([]) })
    return () => { alive = false }
  }, [media?.media_id])
  const link = safe(media?.permalink)
  const order = media?.release?.order_slug ? (media.release.order_mode === 'carousel' ? `#/carousels/${media.release.order_slug}` : `#/own-broll/${media.release.order_slug}`) : ''
  const points = (history || []).filter(p => typeof p.views === 'number' && typeof p.age_hours === 'number')
  const f = funnelOf(media?.funnel)
  return (
    <Sheet open={!!media} onOpenChange={o => { if (!o) onClose() }}>
      <SheetContent className="w-full overflow-y-auto bg-white sm:max-w-xl">
        {media && (
          <>
            <SheetHeader className="px-6 pt-6">
              <SheetTitle>{media.trial ? 'Пробный рилс' : (KIND[media.kind] || 'Пост')} от {mskTime(media.published_at)} МСК</SheetTitle>
              <SheetDescription>
                {media.deleted ? 'Удалён в Instagram — показаны последние сохранённые цифры. ' : ''}Цифры обновлены {mskTime(media.metrics_at)} МСК
              </SheetDescription>
            </SheetHeader>
            <div className="space-y-6 px-6 pb-8">
              {media.thumb && <img src={media.thumb} alt="" className="max-h-80 w-full rounded-lg bg-gray-100 object-contain" />}
              <div className="flex flex-wrap gap-4 text-sm">
                {link && <a className="inline-flex items-center gap-1 text-blue-600 hover:underline" href={link} target="_blank" rel="noopener noreferrer">Открыть в Instagram <ExternalLink className="size-3.5" /></a>}
                {order && <a className="text-blue-600 hover:underline" href={order}>Заказ в цехе →</a>}
                {safe(media.release?.donor_url) && <a className="inline-flex items-center gap-1 text-blue-600 hover:underline" href={safe(media.release?.donor_url)} target="_blank" rel="noopener noreferrer">Донор <ExternalLink className="size-3.5" /></a>}
              </div>
              <section>
                <h3 className="mb-2 text-sm font-semibold text-gray-900">Все показатели</h3>
                <Rows rows={POST_METRICS.map(([key, name, value]) => [key, name, value(media)]).filter(([key, , v]) => key === 'er' || v !== '—').map(([, name, v]) => [name, v] as [string, string])} />
                {media.kind === 'reels' && <p className="mt-2 text-xs text-gray-400">Кривую удержания по секундам Instagram отдаёт только в своём приложении (статистика Reels) — через API её нет, поэтому здесь среднее время просмотра и доля пролистываний в первые 3 секунды.</p>}
              </section>
              <section>
                <h3 className="mb-1 text-sm font-semibold text-gray-900">Просмотры с момента публикации</h3>
                {history == null ? <p className="text-sm text-gray-400">Загружаем…</p>
                  : !points.length ? <p className="text-sm text-gray-500">Замеров пока нет — кривая появится после первого сбора.</p>
                    : (
                      <>
                        <GrowthChart height={210} series={[{ media_id: media.media_id, name: '', kind: media.kind, color: SLOTS[0],
                          points: points.map(p => ({ x: p.age_hours, y: p.views!, at: p.at })) }]} />
                        {points[0].age_hours > GAP_HOURS && <p className="mt-1 text-xs text-gray-400">Первый замер — через {ageText(points[0].age_hours)} после выхода, до него просмотры не измерялись (линия пунктиром).</p>}
                      </>
                    )}
              </section>
              {media.funnel && (
                <section>
                  <h3 className="mb-2 text-sm font-semibold text-gray-900">Автодирект{typeof media.funnel.keyword === 'string' ? ` · слово «${media.funnel.keyword}»` : ''}</h3>
                  <Funnel f={f} />
                </section>
              )}
              {media.caption && (
                <section>
                  <h3 className="mb-1 text-sm font-semibold text-gray-900">Подпись</h3>
                  <p className="whitespace-pre-wrap text-sm text-gray-700">{media.caption}</p>
                </section>
              )}
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}

// ---------- posts table ----------
type SortKey = 'date' | 'views' | 'reach' | 'likes' | 'comments' | 'saves' | 'shares' | 'er' | 'watch' | 'skip' | 'dm'
const sortValue = (m: Media, key: SortKey): number => {
  const v = m.metrics
  switch (key) {
    case 'date': return m.published_at ? Date.parse(m.published_at) : 0
    case 'likes': return v.likes ?? m.likes ?? -1
    case 'comments': return v.comments ?? m.comments ?? -1
    case 'er': return v.reach ? (v.total_interactions ?? 0) / v.reach : -1
    case 'watch': return typeof v.avg_watch_ms !== 'number' ? -1 : m.duration ? v.avg_watch_ms / 1000 / m.duration : v.avg_watch_ms / 1e9
    case 'skip': return v.skip_rate ?? -1
    case 'dm': return m.funnel ? funnelOf(m.funnel).words : -1
    default: return v[key] ?? -1
  }
}

function PostsTable({ media, onOpen }: { media: Media[]; onOpen: (m: Media) => void }) {
  const [sort, setSort] = useState<SortKey>('date')
  const rows = useMemo(() => [...media].sort((a, b) => sortValue(b, sort) - sortValue(a, sort)), [media, sort])
  const cols: [SortKey, string, string][] = [['views', 'Просмотры', ''], ['reach', 'Охват', 'Уникальные аккаунты'], ['likes', 'Лайки', ''], ['comments', 'Комм.', 'Комментарии'],
    ['saves', 'Сохр.', 'Сохранения'], ['shares', 'Репосты', ''], ['er', 'Вовлеч.', 'Взаимодействия / охват'], ['watch', 'Досмотр', 'Среднее время просмотра Reels / доля длины ролика'], ['skip', 'Пролист. 3 с', 'Доля просмотров, брошенных в первые 3 секунды'], ['dm', 'Автодирект', 'Написали слово → получили подарок']]
  const head = (key: SortKey, text: string, title = '') => (
    <th key={key} title={title || undefined} className="whitespace-nowrap px-2.5 py-2 text-right font-medium">
      <button onClick={() => setSort(key)} className={cn('hover:text-gray-900', sort === key ? 'text-gray-900' : 'text-gray-500')}>{text}{sort === key ? ' ↓' : ''}</button>
    </th>
  )
  return (
    <div className="-mx-5 overflow-x-auto">
      <table className="w-full min-w-[1000px] text-sm">
        <thead className="border-b border-gray-200 text-xs">
          <tr>
            <th className="px-5 py-2 text-left font-medium"><button onClick={() => setSort('date')} className={cn('hover:text-gray-900', sort === 'date' ? 'text-gray-900' : 'text-gray-500')}>Публикация{sort === 'date' ? ' ↓' : ''}</button></th>
            {cols.map(([k, t, title]) => head(k, t, title))}
          </tr>
        </thead>
        <tbody>
          {rows.map(m => {
            const f = funnelOf(m.funnel)
            return (
              <tr key={m.media_id} onClick={() => onOpen(m)} className={cn('cursor-pointer border-b border-gray-100 last:border-0 hover:bg-gray-50', m.deleted && 'opacity-60')}>
                <td className="px-5 py-2.5">
                  <div className="flex items-center gap-3">
                    {m.thumb ? <img src={m.thumb} alt="" loading="lazy" className="h-14 w-11 shrink-0 rounded-md bg-gray-100 object-cover" /> : <span className="h-14 w-11 shrink-0 rounded-md bg-gray-100" />}
                    <div className="min-w-0 max-w-[220px]">
                      <div className="flex flex-wrap items-center gap-2 text-xs text-gray-500">
                        <span className={cn('whitespace-nowrap rounded px-1.5 py-0.5 font-medium', m.trial ? 'bg-violet-100 text-violet-700' : 'bg-gray-100 text-gray-700')}>{m.trial ? 'Пробный рилс' : (KIND[m.kind] || 'Пост')}</span>
                        {mskDay(m.published_at)}{m.deleted && <span className="text-red-600">удалён</span>}
                      </div>
                      <p className="mt-0.5 truncate text-gray-900">{(m.caption || '').split('\n')[0] || 'Без подписи'}</p>
                    </div>
                  </div>
                </td>
                {[num(m.metrics.views), num(m.metrics.reach), num(m.metrics.likes ?? m.likes), num(m.metrics.comments ?? m.comments), num(m.metrics.saves), num(m.metrics.shares),
                  percent(m.metrics.total_interactions, m.metrics.reach), watch(m), skip(m),
                  m.funnel ? `${num(f.words)} → ${num(f.got)}` : '—'].map((v, i) => <td key={i} className="whitespace-nowrap px-2.5 py-2.5 text-right tabular-nums text-gray-900">{v}</td>)}
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

// ---------- page ----------
const moscowDate = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Moscow' })
function publishedIn(m: Media, range: StatsRange) {
  if (!m.published_at) return false
  const day = moscowDate.format(new Date(m.published_at))
  return range.start <= day && day <= range.end
}
const rangeQuery = ({ start, end }: StatsRange) => new URLSearchParams({ start, end }).toString()
const rangeDays = ({ start, end }: StatsRange) => (Date.parse(end) - Date.parse(start)) / 86400000 + 1

function followerWindow<T extends { day: string }>(series: T[], range: StatsRange) {
  const inside = series.filter(f => range.start <= f.day && f.day <= range.end)
  const base = series.filter(f => f.day < range.start).at(-1) || inside[0]
  return { inside, base }
}

function addDays(day: string, n: number) {
  const d = new Date(day + 'T12:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10)
}

function AccountView({ id, range }: { id: string; range: StatsRange }) {
  const { data, error } = usePoll<AccountStats>(`/network/stats/accounts/${id}?${rangeQuery(range)}`, 60000)
  const [metric, setMetric] = useState('views')
  const [table, setTable] = useState(false)
  const [open, setOpen] = useState<Media | null>(null)
  if (!data || data.start !== range.start || data.end !== range.end) return error ? <Panel><p className="text-sm text-gray-500">Статистика недоступна: {error}. Повторим через минуту.</p></Panel> : <Loading text="Загружаем статистику…" />
  const acc = data.account, ig = acc.instagram
  const span = rangeDays(range), from = range.start
  const byDay = new Map(data.days.map(d => [d.day, d]))
  const dayList = Array.from({ length: span }, (_, i) => addDays(from, i))
  const sum = (key: string) => sumReadings(data.days.map(d => d[key]))
  const followers = data.followers.filter(f => typeof f.followers === 'number')
  const { inside: inPeriod, base } = followerWindow(followers, range)
  const last = inPeriod[inPeriod.length - 1]
  const growth = last && base && last !== base ? last.followers! - base.followers! : null
  const media = data.media.filter(m => publishedIn(m, range))
  const posted = media.filter(m => !m.deleted).length
  const ft = data.funnel_total || {}
  const totals = funnelOf(ft as any)
  const demo = data.demographics && Object.keys(data.demographics).length ? data.demographics : null
  if (!ig.enabled) return <EmptyState title="Instagram не подключён" description="Подключите аккаунт к сети — статистика начнёт собираться в течение часа." icons={[Users]} />
  return (
    <>
      {ig.error && (
        <div className="mb-6 flex gap-3 rounded-xl border border-red-200 bg-red-50/60 p-4 text-sm text-red-800">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" />
          <div><b>Instagram не отдаёт данные с {mskTime(ig.error_at)} МСК.</b> {ig.error}
            <span className="block text-red-700/80">Ниже — последние сохранённые цифры{ig.ok_at ? ` (на ${mskTime(ig.ok_at)} МСК)` : ''}.</span></div>
        </div>
      )}
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-gray-500">{ig.name ? `${ig.name} · ` : ''}@{ig.username} · обновлено {mskTime(ig.ok_at)} МСК · сбор каждые 15 минут</p>
      </div>
      <div className="mb-6 grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-6">
        <Tile label="Подписчики" value={num(range.end === data.today ? ig.followers : last?.followers)} delta={growth} hint={growth == null ? 'Недостаточно замеров для прироста' : rangeTitle(range)} />
        <Tile label="Просмотры" value={num(sum('views'))} hint={`${rangeTitle(range)} · по замерам Reels`} />
        <Tile label="Охват" value={num(sum('reach'))} hint="сумма охватов по дням" />
        <Tile label="Взаимодействия" value={num(sum('total_interactions'))} hint="лайки, комменты, сохр., репосты" />
        <Tile label="Посещения профиля" value={num(sum('profile_views'))} hint={`переходы по ссылке: ${num(sum('website_clicks'))}`} />
        <Tile label="Публикаций" value={num(posted)} hint={`${rangeTitle(range)} · всего ${num(ig.posts)}`} />
      </div>
      <div className="mb-6 grid grid-cols-1 gap-6 xl:grid-cols-5">
        <Panel title="Подписчики" description="Последний замер каждого дня" className="xl:col-span-2">
          {inPeriod.length ? <LineChart points={inPeriod.map(f => ({ x: Date.parse(f.day + 'T12:00:00Z'), y: f.followers!, label: mskDay(f.day) }))} />
            : <p className="text-sm text-gray-400">За этот период замеров нет.</p>}
        </Panel>
        <Panel title={`${label(metric)} по дням`} description={metric === 'views' ? 'Просмотры Reels по их замерам, день по Москве' : 'Аккаунт целиком · дневной отчёт Instagram (его сутки — по времени США)'} className="xl:col-span-3"
          actions={<button onClick={() => setTable(t => !t)} className="text-xs text-blue-600 hover:underline">{table ? 'График' : 'Таблица'}</button>}>
          {!table && (
            <>
              <div className="mb-3 flex flex-wrap gap-1.5">
                {DAY_METRICS.filter(([k]) => ['views', 'reach', 'accounts_engaged', 'total_interactions', 'profile_views', 'website_clicks', 'comments', 'saves'].includes(k)).map(([k, name]) => (
                  <button key={k} onClick={() => setMetric(k)} className={cn('rounded-md px-2 py-1 text-xs', metric === k ? 'bg-blue-50 font-medium text-blue-700' : 'text-gray-500 hover:bg-gray-100')}>{name}</button>
                ))}
              </div>
              <ColumnChart bars={dayList.map(d => ({ key: d, label: mskDay(d), value: typeof byDay.get(d)?.[metric] === 'number' ? byDay.get(d)![metric] : null }))} />
            </>
          )}
          {table && (
            <div className="-mx-5 max-h-[360px] overflow-auto">
              <table className="w-full min-w-[900px] text-xs">
                <thead className="sticky top-0 bg-white text-gray-500"><tr><th className="px-5 py-2 text-left font-medium">День</th>{DAY_METRICS.map(([k, n]) => <th key={k} className="px-2 py-2 text-right font-medium">{n}</th>)}</tr></thead>
                <tbody>
                  {[...dayList].reverse().map(d => (
                    <tr key={d} className="border-t border-gray-100"><td className="px-5 py-1.5 text-gray-600">{mskDay(d)}{byDay.get(d) && !byDay.get(d)!.final ? <span className="text-gray-400"> · уточняется</span> : ''}</td>
                      {DAY_METRICS.map(([k]) => <td key={k} className="px-2 py-1.5 text-right tabular-nums text-gray-900">{num(byDay.get(d)?.[k])}</td>)}</tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      {data.growth?.length ? <GrowthPanel growth={data.growth} media={data.media} onOpen={setOpen} /> : null}
      <Panel title="Публикации" description={`${num(media.length)} за выбранные даты · показатели публикаций за всё время`} className="mb-6">
        {media.length ? <PostsTable media={media} onOpen={setOpen} /> : <p className="text-sm text-gray-400">За выбранные даты публикаций нет.</p>}
      </Panel>
      <div className="mb-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Panel title="Автодирект" description="Все посты аккаунта за всё время">
          {totals.words ? <Funnel f={totals} /> : <p className="text-sm text-gray-400">Кодовое слово под постами этого аккаунта пока не писали.</p>}
        </Panel>
        <Panel title="Аудитория" description="Возраст, пол, города и страны подписчиков">
          {demo ? (
            <div className="grid grid-cols-1 gap-5 sm:grid-cols-2">
              {demo.gender && <Bars title="Пол" data={demo.gender} />}
              {demo.age && <Bars title="Возраст" data={demo.age} />}
              {demo.city && <Bars title="Города" data={demo.city} />}
              {demo.country && <Bars title="Страны" data={demo.country} />}
            </div>
          ) : <p className="text-sm text-gray-500">Instagram показывает аудиторию только аккаунтам от 100 подписчиков — сейчас {num(ig.followers)}. Данные появятся здесь сами.</p>}
        </Panel>
      </div>
      <PostSheet media={open} onClose={() => setOpen(null)} />
    </>
  )
}

const YT_DAY_METRICS: [string, string][] = [
  ['views', 'Просмотры'], ['engaged_views', 'Заинтересованные просмотры'], ['watch_minutes', 'Время просмотра, мин'], ['likes', 'Лайки'], ['comments', 'Комментарии'],
  ['shares', 'Репосты'], ['subscribers_gained', 'Подписались'], ['subscribers_lost', 'Отписались'],
  ['avg_watch_seconds', 'Среднее время, с'], ['avg_view_percent', 'Средний процент просмотра'],
]
const durationText = (seconds?: number | null) => {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds)) return '—'
  const total = Math.round(seconds), h = Math.floor(total / 3600), m = Math.floor(total / 60) % 60, s = total % 60
  return `${h ? h + ':' + String(m).padStart(2, '0') : m}:${String(s).padStart(2, '0')}`
}
const percentText = (value?: number | null) => typeof value === 'number' && Number.isFinite(value) ? `${num(Math.round(value * 10) / 10)}%` : '—'
const analyticsPeriod = (period?: { start: string; end: string } | null) => period ? `${mskDay(period.start, true)} — ${mskDay(period.end, true)}` : 'За всё время'
const privacyLabel = (privacy?: Media['privacy_status']) => privacy === 'private' ? 'Приватное' : privacy === 'unlisted' ? 'По ссылке' : privacy === 'public' ? 'Публичное' : ''

// Owner 19.10: «источники просмотров, страны, подписчики/нет, устройства, возраст/пол» — YouTube Analytics codes in Russian.
const YT_NAMES: Record<string, string> = {
  SHORTS: 'Лента Shorts', SUBSCRIBER: 'Главная и подписки', YT_CHANNEL: 'Страница канала', YT_SEARCH: 'Поиск YouTube',
  RELATED_VIDEO: 'Рекомендации под видео', YT_OTHER_PAGE: 'Другие страницы YouTube', EXT_URL: 'Внешние сайты',
  NOTIFICATION: 'Уведомления', NO_LINK_OTHER: 'Прямые и неизвестные', NO_LINK_EMBEDDED: 'Встроенный плеер',
  PLAYLIST: 'Плейлисты', YT_PLAYLIST_PAGE: 'Страница плейлиста', END_SCREEN: 'Конечные заставки', HASHTAGS: 'Хэштеги',
  SOUND_PAGE: 'Страница звука', VIDEO_REMIXES: 'Ремиксы', SHORTS_CONTENT_LINKS: 'Ссылки из Shorts', ADVERTISING: 'Реклама',
  CAMPAIGN_CARD: 'Карточки кампаний', ANNOTATION: 'Подсказки', PRODUCT_PAGE: 'Страница товара', LIVE_REDIRECT: 'С трансляции',
  IMMERSIVE_LIVE: 'Трансляции в ленте', PROMOTED: 'Продвижение',
  SUBSCRIBED: 'Подписчики', UNSUBSCRIBED: 'Не подписаны',
  MOBILE: 'Телефон', DESKTOP: 'Компьютер', TABLET: 'Планшет', TV: 'Телевизор', GAME_CONSOLE: 'Игровая приставка', UNKNOWN_PLATFORM: 'Неизвестно',
  shorts: 'Shorts', videoOnDemand: 'Обычные видео', liveStream: 'Трансляции', story: 'Истории', unspecified: 'Не определено',
  female: 'Женщины', male: 'Мужчины', user_specified: 'Другой пол',
}
const regionNames = (() => { try { return new Intl.DisplayNames(['ru'], { type: 'region' }) } catch { return null } })()
const ytName = (k: string) => YT_NAMES[k] || (/^age(\d+)-(\d+)$/.test(k) ? k.replace(/^age(\d+)-(\d+)$/, '$1–$2 лет') : /^age(\d+)-$/.test(k) ? k.replace(/^age(\d+)-$/, '$1+ лет') : k)
const countryName = (k: string) => { if (k === 'ZZ') return 'Не определено'; try { return regionNames?.of(k) || k } catch { return k } }

function YouTubeAudiencePanel({ audience, at, since }: { audience?: Record<string, YouTubeAudience> | null; at?: string | null; since?: string | null }) {
  const [period, setPeriod] = useState<'28' | 'all'>('28')
  const block = audience?.[period]
  const total = (d?: Record<string, number>) => d ? Object.values(d).reduce((a, b) => a + b, 0) : 0
  const views = total(block?.traffic) || total(block?.device)
  // Shares inside each breakdown: YouTube knows e.g. the country only for part of the views.
  const shareOf = (d?: Record<string, number>) => { const t = total(d); return (v: number) => t > 0 ? `${num(v)} · ${Math.round(v / t * 100)}%` : num(v) }
  const countryKnown = total(block?.country)
  const has = (d?: Record<string, number>) => !!d && Object.keys(d).length > 0
  const errors = Object.keys(block?.errors || {})
  return <Panel title="Аудитория" description={`Откуда смотрят, где, кто и с чего · ${since ? `канал с ${mskDay(since)}` : 'весь канал'} · YouTube Analytics`} className="mb-6 min-w-0"
    actions={<FilterTabs tabs={[{ id: '28', label: '28 дней' }, { id: 'all', label: since ? `С ${mskDay(since)}` : 'Всё время' }]} value={period} onChange={v => setPeriod(v as '28' | 'all')} />}>
    {!block ? <p className="text-sm text-gray-500">{since ? `Аудитория с ${mskDay(since)} пересобирается — появится в течение часа.` : 'Аудитория ещё не собрана — появится в течение 6 часов после подключения канала.'}</p> : <>
      <p className="mb-4 text-xs text-gray-500">{mskDay(block.start, true)} — {mskDay(block.end, true)} · дни по тихоокеанскому времени · собрано {mskTime(at)} МСК · обновляется раз в 6 часов{views ? ` · просмотров в отчёте: ${num(views)}` : ''}</p>
      {!views && !has(block.age) ? <p className="text-sm text-gray-500">За этот период у канала нет просмотров — разбивки появятся вместе с ними.</p> :
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2 xl:grid-cols-3">
          {has(block.traffic) && <Bars title="Источники просмотров" data={block.traffic!} limit={10} label={ytName} format={shareOf(block.traffic)} />}
          {has(block.country) && <div><Bars title="Страны" data={block.country!} limit={10} label={countryName} format={shareOf(block.country)} />
            {views > countryKnown && <p className="mt-2 text-xs text-gray-400">Страна известна для {num(countryKnown)} из {num(views)} просмотров.</p>}</div>}
          {has(block.subscribed) && <Bars title="Подписчики или нет" data={block.subscribed!} label={ytName} format={shareOf(block.subscribed)} />}
          {has(block.device) && <Bars title="Устройства" data={block.device!} label={ytName} format={shareOf(block.device)} />}
          {has(block.content_type) && <Bars title="Тип контента" data={block.content_type!} label={ytName} format={shareOf(block.content_type)} />}
          {has(block.age) ? <Bars title="Возраст, % зрителей" data={block.age!} label={ytName} format={percentText} />
            : <div><h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-gray-500">Возраст и пол</h3><p className="text-sm text-gray-500">YouTube скрывает возраст и пол, пока зрителей мало.</p></div>}
          {has(block.gender) && <Bars title="Пол, % зрителей" data={block.gender!} label={ytName} format={percentText} />}
        </div>}
      {errors.length > 0 && <p className="mt-4 text-xs text-amber-700">Не все разбивки получены ({errors.length}): {Object.values(block.errors!).join('; ')}. Повторим через 6 часов.</p>}
    </>}
  </Panel>
}

function RetentionChart({ retention, duration, loading, error }: { retention?: Retention; duration?: number | null; loading: boolean; error?: string | null }) {
  const [mode, setMode] = useState<'retention' | 'relative'>('retention')
  const points = (retention?.points || []).filter(p => Number.isFinite(p.elapsed_ratio) && p.elapsed_ratio > 0 && p.elapsed_ratio <= 1 && Number.isFinite(p.watch_ratio) && p.watch_ratio >= 0)
  const relative = mode === 'relative'
  const visible = points.filter(p => !relative || typeof p.relative_performance === 'number' && Number.isFinite(p.relative_performance))
  const formatPosition = (ratio: number) => typeof duration === 'number' && duration > 0 ? durationText(ratio * duration) : percentText(ratio * 100)
  const last = points.find(p => p.elapsed_ratio === 1)
  return <section className="rounded-xl border border-gray-200 p-4" aria-label="Удержание видео">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <h3 className="text-base font-semibold text-gray-900">Удержание аудитории</h3>
      {points.some(p => typeof p.relative_performance === 'number') && <div className="flex gap-2 text-xs">
        <button className={cn('rounded-md px-2 py-1', !relative ? 'bg-blue-50 text-blue-700' : 'text-gray-500')} onClick={() => setMode('retention')}>Удержание, %</button>
        <button className={cn('rounded-md px-2 py-1', relative ? 'bg-blue-50 text-blue-700' : 'text-gray-500')} onClick={() => setMode('relative')}>Сравнение</button>
      </div>}
    </div>
    {loading && <p className="py-6 text-sm text-gray-400">Загружаем удержание…</p>}
    {error && <p className="mb-3 text-sm text-amber-700">Не удалось обновить график: {error}</p>}
    {!loading && retention && (retention.stale || retention.status === 'error') && <p className="mb-3 text-sm text-amber-700">
      {points.length ? `Показана сохранённая кривая на ${mskTime(retention.ok_at)} МСК.` : 'Не удалось получить удержание.'} {retention.error || 'Ожидается обновление.'}
    </p>}
    {!loading && visible.length > 0 ? <>
      <p className="mb-2 text-xs leading-relaxed text-gray-500">{relative ? 'Индекс 0–1 относительно видео похожей длины; 0,5 — медиана. Это не процент оставшихся зрителей.' : 'Просмотры каждого участка относительно просмотров ролика. Повторы могут дать больше 100%.'}</p>
      <LineChart points={visible.map(p => ({ x: p.elapsed_ratio, y: relative ? p.relative_performance! : p.watch_ratio * 100, label: `${formatPosition(p.elapsed_ratio)} · ${percentText(p.elapsed_ratio * 100)} ролика` }))}
        height={240} minY={0} maxY={relative ? 1 : 100} format={relative ? num : percentText} axisFormat={relative ? num : percentText}
        xLabel={formatPosition} ariaLabel={relative ? 'График сравнительного удержания' : 'График удержания'} />
      <p className="mt-1 text-right text-xs text-gray-400">{typeof duration === 'number' && duration > 0 ? 'Время от начала ролика' : 'Позиция в ролике'}</p>
      {!relative && last && <p className="mt-3 text-sm text-gray-600">Удержание в конце: <b className="text-gray-900">{percentText(last.watch_ratio * 100)}</b></p>}
      <p className="mt-2 text-xs text-gray-400">{analyticsPeriod(retention?.period)} · собрано {mskTime(retention?.ok_at)} МСК</p>
    </> : !loading && !error && retention?.status !== 'error' ? <p className="py-5 text-sm leading-relaxed text-gray-500">{retention?.status === 'unavailable' ? 'YouTube не предоставил удержание для этого ролика.' : retention?.status === 'pending' || !retention ? 'Удержание ещё не собрано. График появится после получения данных YouTube.' : 'YouTube пока не вернул кривую удержания. Для нового ролика нужны просмотры и время на обработку аналитики.'}</p> : null}
  </section>
}

function YouTubeVideoSheet({ media, onClose }: { media: Media | null; onClose: () => void }) {
  const link = safe(media?.permalink)
  const { data, error } = usePoll<YouTubeHistory>(media ? `/network/stats/media/${encodeURIComponent(media.media_id)}` : null, 60000)
  const detail = data?.media_id === media?.media_id ? data : null
  return <Sheet open={!!media} onOpenChange={o => { if (!o) onClose() }}>
    <SheetContent className="w-full overflow-y-auto bg-white sm:max-w-3xl">
      {media && <>
        <SheetHeader className="px-6 pt-6">
          <SheetTitle>{(media.caption || '').split('\n')[0] || 'Видео YouTube'}</SheetTitle>
          <SheetDescription>{media.deleted ? 'Удалено с YouTube — показаны последние сохранённые цифры' : privacyLabel(media.privacy_status)} · Загружено {mskTime(media.published_at)} МСК</SheetDescription>
        </SheetHeader>
        <div className="space-y-5 px-6 pb-6">
          {media.thumb && <img src={media.thumb} alt="" className="mt-4 max-h-64 w-full rounded-lg bg-gray-100 object-contain" />}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Tile label="Среднее время просмотра" value={typeof media.metrics.avg_watch_seconds === 'number' ? `${num(media.metrics.avg_watch_seconds)} с` : '—'} />
            <Tile label="Средний процент просмотра" value={percentText(media.metrics.avg_view_percent)} />
            <Tile label="Вовлечённость, ER" value={percentText(media.metrics.engagement_rate_percent)} hint="Взаимодействия на 100 просмотров" />
          </div>
          <RetentionChart key={media.media_id} retention={detail?.retention} duration={media.duration} loading={!detail && !error} error={error} />
          <p className="text-xs text-gray-500">Текущие показатели за всё время · обновлено {mskTime(media.data_at || media.metrics_at)} МСК</p>
          <Rows rows={[
            ['Просмотры', num(media.metrics.views)], ['Лайки', num(media.metrics.likes ?? media.likes)],
            ['Комментарии', num(media.metrics.comments ?? media.comments)], ['Длительность', durationText(media.duration)],
          ]} />
          <div>
            <h3 className="mb-1 text-sm font-semibold">YouTube Analytics</h3>
            <p className="mb-2 text-xs text-gray-500">{analyticsPeriod(media.analytics_period)} · {media.analytics_at ? `собрано ${mskTime(media.analytics_at)} МСК; данные Google поступают с задержкой` : 'данные пока не получены'}</p>
            <Rows rows={[
              ['Заинтересованные просмотры', num(media.metrics.engaged_views)],
              ['Среднее время просмотра', typeof media.metrics.avg_watch_seconds === 'number' ? `${num(media.metrics.avg_watch_seconds)} с` : '—'],
              ['Средний процент просмотра', typeof media.metrics.avg_view_percent === 'number' ? `${num(media.metrics.avg_view_percent)}%` : '—'],
              ['Время просмотра', typeof media.metrics.watch_minutes === 'number' ? `${num(media.metrics.watch_minutes)} мин` : '—'],
              ['Репосты', num(media.metrics.shares)], ['Подписались', num(media.metrics.subscribers_gained)], ['Отписались', num(media.metrics.subscribers_lost)],
            ]} />
          </div>
          <section>
            <h3 className="mb-2 text-sm font-semibold">Вовлечённость</h3>
            <Rows rows={[
              ['Взаимодействия', num(media.metrics.engagements)],
              ['Взаимодействия на 100 просмотров, ER', percentText(media.metrics.engagement_rate_percent)],
              ['Просмотры в расчёте ER', num(media.metrics.analytics_views)],
              ['Лайки в расчёте ER', num(media.metrics.analytics_likes)],
              ['Комментарии в расчёте ER', num(media.metrics.analytics_comments)],
              ['Репосты в расчёте ER', num(media.metrics.analytics_shares)],
            ]} />
            <p className="mt-2 text-xs leading-relaxed text-gray-500">ER = (лайки + комментарии + репосты) ÷ просмотры × 100. Все значения взяты из одного отчёта YouTube Analytics за один период. Это число взаимодействий, а не доля уникальных людей; возможны значения выше 100%.</p>
          </section>
          {link && <a href={link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-sm text-blue-600 hover:underline">Открыть в YouTube <ExternalLink className="size-3.5" /></a>}
          {media.caption?.includes('\n') && <p className="whitespace-pre-wrap break-words text-sm text-gray-600">{media.caption.split('\n').slice(1).join('\n')}</p>}
        </div>
      </>}
    </SheetContent>
  </Sheet>
}

function YouTubeView({ id, range }: { id: string; range: StatsRange }) {
  const { data, error } = usePoll<AccountStats>(`/network/stats/accounts/${id}?platform=youtube&${rangeQuery(range)}`, 60000)
  const [metric, setMetric] = useState('views')
  const [table, setTable] = useState(false)
  const [open, setOpen] = useState<Media | null>(null)
  if (!data || data.start !== range.start || data.end !== range.end) return error ? <Panel><p className="text-sm text-gray-500">Статистика YouTube недоступна: {error}. Повторим через минуту.</p></Panel> : <Loading text="Загружаем YouTube…" />
  const yt = data.account.youtube
  if (!yt.enabled) return <EmptyState title="YouTube не подключён" description="Подключите канал, чтобы собирать его статистику." icons={[Users]} />
  const span = rangeDays(range), from = range.start
  const days = data.days
  const byDay = new Map(days.map(d => [d.day, d]))
  const dayList = Array.from({ length: span }, (_, i) => addDays(from, i))
  const sum = (key: string): number | null => {
    const values = days.map(d => d[key]).filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
    return values.length ? values.reduce((a, b) => a + b, 0) : null
  }
  const available = data.available_through || yt.available_through
  const gained = sum('subscribers_gained'), lost = sum('subscribers_lost')
  const { inside: followers } = followerWindow(data.followers.filter(f => typeof f.followers === 'number'), range)
  const videos = data.media.filter(m => publishedIn(m, range)).sort((a, b) => Number(a.deleted) - Number(b.deleted) || String(b.published_at || '').localeCompare(String(a.published_at || '')))
  const removed = videos.filter(m => m.deleted).length
  const metricName = YT_DAY_METRICS.find(([k]) => k === metric)?.[1] || metric
  const rangeHint = days.length ? `${days.length} из ${span} ${span === 1 ? 'дня' : 'дней'} с данными` : 'Google ещё не вернул данные за период'
  const channelLink = safe(yt.url)
  return <>
    {yt.error && <div className="mb-5 flex gap-3 rounded-xl border border-red-200 bg-red-50/60 p-4 text-sm text-red-800">
      <AlertTriangle className="mt-0.5 size-4 shrink-0" /><div><b>Не удалось обновить YouTube.</b> {yt.error}<span className="block">Ниже — последние сохранённые данные{yt.ok_at ? ` на ${mskTime(yt.ok_at)} МСК` : ''}.</span></div>
    </div>}
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <div><h2 className="text-lg font-semibold text-gray-900">Показатели канала сейчас</h2>
        <p className="mt-1 text-sm text-gray-500">{yt.name || 'YouTube'} · {yt.handle} · обновлено {mskTime(yt.ok_at)} МСК</p>
      </div>
      {channelLink && <a href={channelLink} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 text-sm text-blue-600 hover:underline">Открыть канал <ExternalLink className="size-3.5" /></a>}
    </div>
    <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
      <Tile label="Подписчики" value={yt.hidden_subscribers ? 'скрыты' : num(yt.subscribers)} hint={yt.hidden_subscribers ? 'Канал скрывает число подписчиков' : 'YouTube округляет число подписчиков'} />
      {data.hidden_before
        ? <Tile label={`Просмотры с ${mskDay(data.hidden_before.since)}`} value={displayReading(sumReadings(data.media.filter(m => !m.deleted).map(m => m.metrics.views)))} hint="Сумма по видео, вышедшим с этого дня" />
        : <Tile label="Просмотры за всё время" value={num(yt.views)} hint="По данным канала YouTube" />}
      <Tile label="Видео" value={num(yt.posts)} hint="Публичных видео на канале" />
    </div>
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <h2 className="text-lg font-semibold text-gray-900">За выбранный период</h2>
    </div>
    <p className="mb-4 text-xs leading-relaxed text-gray-500">
      {rangeTitle(range)} · Дни YouTube Analytics — по тихоокеанскому времени (Лос-Анджелес).
      {available ? ` Последний день с данными: ${mskDay(available)}.` : ' Дневных данных пока нет.'} Последние дни могут поступать с задержкой; пропуски не считаются нулями.
    </p>
    {yt.analytics_error && <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">Аналитика временно недоступна: {yt.analytics_error}. Показаны сохранённые значения; общие показатели канала обновляются отдельно.</div>}
    <div className="mb-6 grid grid-cols-1 gap-4 sm:grid-cols-3">
      <Tile label="Просмотры за период" value={displayReading(sum('views'))} hint={data.view_scope_since ? `По роликам, вышедшим с ${mskDay(data.view_scope_since)}` : rangeHint} />
      <Tile label="Время просмотра, мин" value={num(sum('watch_minutes'))} hint={rangeHint} />
      <Tile label="Подписались / отписались" value={`${num(gained)} / ${num(lost)}`} delta={gained != null && lost != null ? gained - lost : null} hint={rangeHint} />
    </div>
    <div className="mb-6 grid grid-cols-1 gap-6 xl:grid-cols-5">
      <Panel title="Подписчики" description="Последний замер каждого дня по Москве" className="min-w-0 xl:col-span-2">
        {followers.length ? <LineChart points={followers.map(f => ({ x: Date.parse(f.day + 'T12:00:00Z'), y: f.followers!, label: mskDay(f.day) }))} /> : <p className="text-sm text-gray-400">За этот период замеров нет.</p>}
      </Panel>
      <Panel title={`${metricName} по дням`} description={data.view_scope_since ? `Просмотры по роликам с ${mskDay(data.view_scope_since)} · YouTube Analytics` : 'Весь канал · YouTube Analytics'} className="min-w-0 xl:col-span-3"
        actions={<button onClick={() => setTable(t => !t)} className="text-xs text-blue-600 hover:underline">{table ? 'График' : 'Таблица'}</button>}>
        {!table ? <>
          <div className="mb-3 flex flex-wrap gap-1.5">{YT_DAY_METRICS.map(([k, name]) => <button key={k} onClick={() => setMetric(k)} className={cn('rounded-md px-2 py-1 text-xs', metric === k ? 'bg-blue-50 font-medium text-blue-700' : 'text-gray-500 hover:bg-gray-100')}>{name}</button>)}</div>
          {days.length ? <ColumnChart bars={dayList.map(d => ({ key: d, label: mskDay(d), value: typeof byDay.get(d)?.[metric] === 'number' ? byDay.get(d)![metric] : null }))} /> : <p className="py-8 text-sm text-gray-400">Google пока не вернул дневную статистику за этот период.</p>}
        </> : <div className="-mx-5 max-h-[360px] overflow-auto"><table className="w-full min-w-[950px] text-xs">
          <thead className="sticky top-0 bg-white text-gray-500"><tr><th className="px-5 py-2 text-left font-medium">День</th>{YT_DAY_METRICS.map(([k, n]) => <th key={k} className="px-2 py-2 text-right font-medium">{n}</th>)}</tr></thead>
          <tbody>{[...dayList].reverse().map(d => <tr key={d} className="border-t border-gray-100"><td className="px-5 py-1.5 text-gray-600">{mskDay(d)}</td>{YT_DAY_METRICS.map(([k]) => <td key={k} className="px-2 py-1.5 text-right tabular-nums text-gray-900">{num(byDay.get(d)?.[k])}</td>)}</tr>)}</tbody>
        </table></div>}
      </Panel>
    </div>
    {data.growth?.length ? <GrowthPanel growth={data.growth} media={data.media} onOpen={setOpen} /> : null}
    <YouTubeAudiencePanel audience={data.audience} at={data.audience_at} since={data.hidden_before?.since} />
    <Panel title="Видео на канале" description={`${num(videos.length - removed)} видео за выбранные даты${removed ? ` · удалённых ${num(removed)}` : ''}${data.hidden_before?.count ? ` · старых до ${data.hidden_before.since.split('-').reverse().slice(0, 2).join('.')} не показываем: ${num(data.hidden_before.count)}` : ''} · показатели за всё время · нажмите на название — удержание и все метрики`} className="mb-6 min-w-0">
      {yt.uploads_complete === false && <p className="mb-3 text-xs text-amber-700">Список загружен частично. Общие показатели выше относятся ко всему каналу.</p>}
      {videos.length ? <div className="-mx-5 overflow-x-auto"><table className="w-full min-w-[1000px] text-sm">
        <thead className="border-b border-gray-100 text-xs text-gray-500"><tr><th className="px-5 py-2 text-left font-medium">Видео</th>{['Длительность', 'Просмотры', 'Лайки', 'Комментарии', 'Ср. просмотр', 'Ср. % просмотра', 'Вовлечённость, ER'].map(t => <th key={t} className="px-3 py-2 text-right font-medium">{t}</th>)}</tr></thead>
        <tbody>{videos.map(m => <tr key={m.media_id} className={cn('border-b border-gray-100 last:border-0 hover:bg-gray-50', m.deleted && 'opacity-60')}>
          <td className="px-5 py-3"><button onClick={() => setOpen(m)} className="flex items-center gap-3 text-left hover:text-blue-600">
            {m.thumb ? <img src={m.thumb} loading="lazy" alt="" className="h-14 w-20 shrink-0 rounded-md bg-gray-100 object-cover" /> : <span className="h-14 w-20 shrink-0 rounded-md bg-gray-100" />}
            <span className="min-w-0 max-w-[320px]"><span className="block truncate font-medium">{(m.caption || '').split('\n')[0] || 'Видео YouTube'}</span><span className="mt-0.5 block text-xs text-gray-400">{mskDay(m.published_at, true)}{m.deleted ? ' · Удалено с YouTube — последние цифры' : privacyLabel(m.privacy_status) ? ` · ${privacyLabel(m.privacy_status)}` : ''}</span></span>
          </button></td>
          {[durationText(m.duration), num(m.metrics.views), num(m.metrics.likes ?? m.likes), num(m.metrics.comments ?? m.comments), typeof m.metrics.avg_watch_seconds === 'number' ? `${num(m.metrics.avg_watch_seconds)} с` : '—', percentText(m.metrics.avg_view_percent), percentText(m.metrics.engagement_rate_percent)].map((v, i) => <td key={i} className="whitespace-nowrap px-3 py-3 text-right tabular-nums">{v}</td>)}
        </tr>)}</tbody>
      </table></div> : <p className="text-sm text-gray-400">{yt.ok_at ? 'За выбранные даты видео нет.' : 'Список появится после первого сбора данных.'}</p>}
    </Panel>
    <p className="mb-6 text-xs text-gray-400">Канал проверяется каждые 15 минут, в том числе при остановленной публикации. Новые видео первые 6 часов обновляются каждые 15 минут, первые двое суток — раз в час, потом реже (неделя — раз в 6 ч, месяц — раз в сутки, старше — раз в неделю). Полный список видео и дневная статистика — раз в час.</p>
    <YouTubeVideoSheet key={open?.media_id || 'closed'} media={open} onClose={() => setOpen(null)} />
  </>
}

// ---------- all heroines together ----------
// Owner 28.10: «плашка общая статистика … общее кол-во просмотров/подписок/переходов и тд» — every heroine,
// Instagram and YouTube summed for the period (stats_view.totals); the table splits the same numbers by heroine.
interface TotalsRow { account: string; platform: PlatformName; day: string }
interface Totals extends StatsRange {
  today: string; accounts: StatsAccount[]; funnel_total: Record<string, number>
  youtube_view_days: { account: string; day: string; views: number }[]
  days: (TotalsRow & { metrics: Metrics; views_source?: 'reels' })[]; followers: (TotalsRow & { followers: number; first_at?: string; today_change?: number | null })[]; posts: (TotalsRow & { deleted: boolean; views: number })[]
}
const connected = (a: StatsAccount, p: PlatformName) => p === 'youtube' ? a.youtube.enabled : a.instagram.enabled
type Reading = number | null | undefined
function sumReadings(values: Reading[]): number | null {
  const known = values.filter((v): v is number => typeof v === 'number' && Number.isFinite(v))
  return known.length ? known.reduce((sum, value) => sum + value, 0) : null
}
const displayReading = (v: Reading) => v == null ? 'нет данных' : num(v)
const followersNow = (a: StatsAccount, p: PlatformName) => connected(a, p)
  ? (p === 'youtube' ? a.youtube.subscribers : a.instagram.followers) : null
const signed = (v: number) => <span className={v > 0 ? 'text-green-700' : v < 0 ? 'text-red-600' : 'text-gray-400'}>{v > 0 ? '+' : ''}{num(v)}</span>

function TotalsPanel({ range }: { range: StatsRange }) {
  const { data, error } = usePoll<Totals>(`/network/stats/totals?${rangeQuery(range)}`, 60000)
  if (!data || data.start !== range.start || data.end !== range.end) return error ? <Panel title="Общая статистика"><p className="text-sm text-gray-500">Не удалось загрузить статистику за эти даты. {error}</p></Panel> : <Loading text="Считаем общую статистику…" />
  const from = range.start
  const days = data.days
  const sum = (key: string, account?: string, platform?: PlatformName) => sumReadings(days
    .filter(d => (!account || d.account === account) && (!platform || d.platform === platform))
    .map(d => d.metrics[key]))
  const youtubeDays = data.youtube_view_days
  const interactions = (account: string) => sumReadings([
    sum('total_interactions', account, 'instagram'), sum('likes', account, 'youtube'),
    sum('comments', account, 'youtube'), sum('shares', account, 'youtube'),
  ])
  const { today, followers: readings } = data
  const todayOnly = from === today && range.end === today
  const todayFollowers = readings.filter(f => f.day === data.today)
  const openings = new Set(todayFollowers.flatMap(f => f.first_at ? [
    new Date(f.first_at).toLocaleTimeString('ru-RU', { timeZone: 'Europe/Moscow', hour: '2-digit', minute: '2-digit' })
  ] : []))
  const changeHint = openings.size === 1 ? `с ${[...openings][0]} МСК` : 'с первого замера сегодня'
  function followerStats(account: StatsAccount, platform: PlatformName) {
    const series = readings.filter(f => f.account === account.id && f.platform === platform)
    const { inside, base } = followerWindow(series, range)
    const last = inside.at(-1)
    const followers = range.end === today ? followersNow(account, platform) : last?.followers
    const growth = todayOnly ? last?.today_change : last && base && last !== base ? last.followers - base.followers : null
    return { followers, growth }
  }
  const rows = data.accounts.map(a => {
    const platforms = (['instagram', 'youtube'] as PlatformName[]).filter(p => connected(a, p))
    const streams = platforms.map(p => followerStats(a, p))
    // Owner 25.11: «разграничение прирост на ютуб/инстаграм» — growth per platform, not the sum.
    const platformGrowth = (p: PlatformName) => connected(a, p) ? followerStats(a, p).growth ?? null : null
    return {
      a,
      followers: sumReadings(streams.map(r => r.followers)),
      growthInstagram: platformGrowth('instagram'),
      growthYoutube: platformGrowth('youtube'),
      views: sum('views', a.id, 'instagram'),
      youtube: connected(a, 'youtube') ? sumReadings(youtubeDays.filter(d => d.account === a.id).map(d => d.views)) : null,
      interactions: interactions(a.id),
      visits: sum('profile_views', a.id, 'instagram'),
      clicks: sum('website_clicks', a.id, 'instagram'),
    }
  })
  type Col = Exclude<keyof typeof rows[number], 'a'>
  const COLS: [Col, string][] = [['followers', 'Подписчики'], ['growthInstagram', 'Прирост Instagram'], ['growthYoutube', 'Прирост YouTube'], ['views', 'Просмотры Instagram'], ['youtube', 'Просмотры YouTube'], ['interactions', 'Взаимодействия'], ['visits', 'Посещения профиля'], ['clicks', 'Переходы по ссылке']]
  const total = Object.fromEntries(COLS.map(([k]) => [k, sumReadings(rows.map(r => r[k]))])) as Record<Col, number | null>
  const totalGrowth = sumReadings([total.growthInstagram, total.growthYoutube])
  const byPlatform = (p: PlatformName) => sumReadings(data.accounts.filter(a => connected(a, p)).map(a => followerStats(a, p).followers))
  const cell = (k: Col, v: number | null) => (k === 'growthInstagram' || k === 'growthYoutube') && v !== null ? signed(v) : displayReading(v)
  return (
    <Panel title="Общая статистика" className="mb-6">
      <div className="mb-4 grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-5">
        <Tile label="Подписчики" value={displayReading(total.followers)} delta={totalGrowth} hint={todayOnly ? (totalGrowth == null ? 'Прирост за сегодня: нет данных' : changeHint) : rangeTitle(range)} note={`Instagram ${displayReading(byPlatform('instagram'))} · YouTube ${displayReading(byPlatform('youtube'))}`} />
        <Tile label="Просмотры" value={displayReading(sumReadings([total.views, total.youtube]))} hint={rangeTitle(range)} note={`Instagram ${displayReading(total.views)} · YouTube ${displayReading(total.youtube)} · по замерам роликов`} />
        <Tile label="Взаимодействия" value={displayReading(total.interactions)} hint={todayOnly && total.interactions == null ? 'Ждём дневные данные о взаимодействиях' : 'лайки, комменты, сохр., репосты'} />
        <Tile label="Посещения профиля" value={displayReading(total.visits)} hint={todayOnly && total.visits == null ? 'Ждём дневной отчёт Instagram' : 'Instagram'} />
        <Tile label="Переходы по ссылке" value={displayReading(total.clicks)} hint={todayOnly && total.clicks == null ? 'Ждём дневной отчёт Instagram' : undefined} />
      </div>
      <div className="-mx-5 overflow-x-auto">
        <table className="w-full min-w-[920px] text-sm">
          <thead className="border-b border-gray-100 text-xs text-gray-500"><tr><th className="px-5 py-2 text-left font-medium">Героиня</th>{COLS.map(([k, n]) => <th key={k} className="px-3 py-2 text-right font-medium">{n}</th>)}</tr></thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.a.id} className="border-b border-gray-100 hover:bg-gray-50">
                <td className="px-5 py-2"><a href={`#/stats/${r.a.id}`} className="flex items-center gap-2.5 font-medium text-gray-900 hover:text-blue-600"><Avatar acc={r.a} size="size-7" />{heroineName(r.a)}</a></td>
                {COLS.map(([k]) => <td key={k} title={k === 'views' ? 'По замерам Reels, день по Москве' : undefined} className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-gray-900">{cell(k, r[k])}</td>)}
              </tr>
            ))}
            <tr className="font-semibold">
              <td className="px-5 py-2 text-gray-900">Всего</td>
              {COLS.map(([k]) => <td key={k} className="whitespace-nowrap px-3 py-2 text-right tabular-nums text-gray-900">{cell(k, total[k])}</td>)}
            </tr>
          </tbody>
        </table>
      </div>
    </Panel>
  )
}

// ---------- «Обновить» (owner 2026-11-18: «добавить сюда кнопку чтобы я нажимал и статистика обновлялась») ----------
// POST writes control/stats-refresh.json; root's net-stats-refresh.path runs `net channels` at once (about a minute),
// then every block of the page reloads. Without the button the timer collects every 15 min (:07/:22/:37/:52 МСК).
interface RefreshState { requested_at?: string | null; running: boolean; stuck: boolean; finished_at?: string | null; ok?: boolean | null; collected_at?: string | null }
const clock = (v?: string | null) => v ? new Date(v).toLocaleTimeString('ru-RU', { timeZone: 'Europe/Moscow', hour: '2-digit', minute: '2-digit' }) : '—'

function RefreshButton({ onDone }: { onDone: () => void }) {
  const { data: polled } = usePoll<RefreshState>('/network/stats/refresh', 30000)
  const [live, setLive] = useState<RefreshState | null>(null)
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const alive = useRef(true)
  const resumed = useRef(false)
  useEffect(() => () => { alive.current = false }, [])
  const watch = async (first: RefreshState) => {
    setBusy(true); setNote(null)
    let s = first
    for (let i = 0; s.running && i < 120 && alive.current; i++) {
      await new Promise(r => setTimeout(r, 3000))
      try { s = await api<RefreshState>('/network/stats/refresh') } catch { /* the server restarts or the tunnel blinks: keep waiting */ }
      if (alive.current) setLive(s)
    }
    if (!alive.current) return
    setBusy(false)
    if (s.running || s.stuck) setNote('Сбор не уложился в 5 минут — цифры придут по расписанию')
    else if (s.ok === false) setNote('Сбор закончился ошибкой — пока прошлые цифры')
    else onDone()
  }
  // a page opened while a collection runs picks it up
  useEffect(() => { if (polled?.running && !busy && !resumed.current) { resumed.current = true; watch(polled) } }, [polled])
  const start = async () => {
    setBusy(true); setNote(null)
    try { const s = await api<RefreshState>('/network/stats/refresh', { method: 'POST', body: '{}' }); if (alive.current) setLive(s); await watch(s) }
    catch (e: any) { if (alive.current) { setBusy(false); setNote(e.message) } }
  }
  const s = live && polled ? ((live.collected_at || '') >= (polled.collected_at || '') ? live : polled) : live || polled
  return (
    <div className="flex items-center gap-3">
      <span className="text-sm text-gray-500" aria-live="polite">
        {busy ? 'Собираем свежие цифры, около минуты…' : note || (s?.collected_at ? `Данные на ${clock(s.collected_at)}` : '')}
      </span>
      <Button variant="outline" onClick={start} disabled={busy}>
        {busy ? <Loader2 className="animate-spin" /> : <RefreshCw />}Обновить
      </Button>
    </div>
  )
}

export function StatsPage({ account, platform }: { account?: string; platform?: string }) {
  const { data, error, reload } = usePoll<{ accounts: StatsAccount[]; today: string; first_day: string | null }>('/network/stats', 60000)
  const [refreshed, setRefreshed] = useState(0)
  const [selectedDates, setSelectedDates] = useState<StatsRange | null>(null)
  const weekStart = data ? addDays(data.today, -6) : ''
  const range = data && (selectedDates || {
    start: data.first_day && data.first_day > weekStart ? data.first_day : weekStart,
    end: data.today,
  })
  const accounts = data?.accounts || []
  const current = account && accounts.some(a => a.id === account) ? account : accounts[0]?.id
  const selected = accounts.find(a => a.id === current)
  const currentPlatform: PlatformName = platform === 'youtube' || platform === 'instagram' ? platform : selected ? channelPlatforms(selected)[0] : 'instagram'
  return (
    <div className="mx-auto w-full max-w-[1400px] px-8 py-7">
      <PageHeader title="Статистика" subtitle="Выберите героиню и её канал — Instagram или YouTube: подписчики, просмотры и публикации"
        actions={range && data && <><RefreshButton onDone={() => { setRefreshed(n => n + 1); reload().catch(() => {}) }} /><StatsDates value={range} earliest={data.first_day || undefined} today={data.today} onChange={setSelectedDates} /></>} />
      {!data ? (error ? <Panel><p className="text-sm text-gray-500">Статистика недоступна: {error}. Повторим через минуту.</p></Panel> : <Loading text="Загружаем аккаунты…" />)
        : !accounts.length ? <EmptyState title="Аккаунтов пока нет" description="Карточки появятся после настройки сети." icons={[Users]} />
          : range && (
            <>
              <TotalsPanel key={`totals:${refreshed}`} range={range} />
              <Picker accounts={accounts} current={current!} platform={currentPlatform} />
              {currentPlatform === 'youtube' ? <YouTubeView key={`youtube:${current}:${refreshed}`} id={current!} range={range} /> : <AccountView key={`instagram:${current}:${refreshed}`} id={current!} range={range} />}
            </>
          )}
    </div>
  )
}
