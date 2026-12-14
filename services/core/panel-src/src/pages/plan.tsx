// Owner 2026-10-24: «база что выкладывать… контент-план на неделю», «вся неделя», «сам, если не убрал» — the network
// makes the week's posts ahead; here each one is ready to watch with its captions, word and gift, and «Убрать» takes it
// back (the network puts the next donor of the base there and makes a replacement).
// Owner 2026-11-20: «сделать компактным… весь текст под шторкой… окна ролика уменьшить, убрать ролик донора, в ряд
// поставить больше роликов» — a day is one row of small cards (our video, title, word, buttons); the donor is a link and
// the captions and the gift open under the row by «Тексты».
import { useEffect, useRef, useState, type DragEvent, type JSX, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { toast } from 'sonner'
import { CalendarDays, Check, ChevronDown, ChevronLeft, ChevronRight, ChevronsDownUp, ChevronsUpDown, ExternalLink, Film, GalleryHorizontalEnd, GripVertical, Play, RotateCcw, ThumbsUp, Trash2, X } from 'lucide-react'
import { usePoll } from '@/lib/hooks'
import { api } from '@/lib/api'
import { Loading, PageHeader, Panel, useConfirm } from '@/components/page'
import { EmptyState } from '@/components/empty-state'
import { Button } from '@/components/ui/button'

interface Post {
  word?: string | null; video?: string | null; cover?: string | null; slides: string[]
  instagram?: { caption: string } | null; youtube?: { title?: string; description?: string; hashtags?: string[]; tags?: string[] } | null
}
interface Slot {
  account: string; nick: string; kind: string; time?: string; date: string; release: string; state: string; state_text: string
  group?: string; donor_id?: string; topic?: string; error?: string | null; removable?: boolean; gift?: string | null
  order?: { slug: string; href: string } | null; post?: Post | null; links?: { platform: string; format: string; url: string }[]
  donor?: { base: string; url?: string; title?: string; author?: string; platform?: string; thumb?: boolean; variant?: boolean }
  approved?: boolean; approvable?: boolean; swappable?: boolean; droppable?: boolean
  rateable?: boolean; rating?: number | null
  remakeable?: boolean; remaking?: boolean
}
interface Plan {
  days: { date: string; slots: Slot[] }[]; counts: Record<string, number>; total: number; plan_days: number
  accounts: number; running: boolean; lead_days: number; require_approval?: boolean
}

const TONE: Record<string, string> = {
  review: 'bg-amber-100 text-amber-800',
  ready: 'bg-emerald-100 text-emerald-700', making: 'bg-violet-100 text-violet-700', queued: 'bg-blue-50 text-blue-700',
  out: 'bg-gray-900 text-white', problem: 'bg-red-100 text-red-700', removing: 'bg-amber-100 text-amber-800',
}
const safe = (v?: string) => { try { const u = new URL(v || ''); return ['http:', 'https:'].includes(u.protocol) ? u.href : '' } catch { return '' } }
const daysWord = (n: number) => n % 10 === 1 && n % 100 !== 11 ? 'день' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'дня' : 'дней'
const weekday = (date: string, index: number) => {
  const text = new Date(`${date}T12:00:00+03:00`).toLocaleDateString('ru-RU', { timeZone: 'Europe/Moscow', weekday: 'long', day: 'numeric', month: 'long' })
  return text.charAt(0).toUpperCase() + text.slice(1) + (index === 0 ? ' · сегодня' : index === 1 ? ' · завтра' : '')
}
const PLATFORM: Record<string, string> = { instagram: 'Instagram', youtube: 'YouTube' }

// owner 28.10: «скрывать дни под шторкой» — a day slides shut under its header, which keeps a one-line tally of its posts;
// the hidden days are remembered in this browser.
const CLOSED_KEY = 'ceh.plan.closed'
const DAY_GROUPS = ['problem', 'review', 'empty', 'removing', 'making', 'queued', 'ready', 'out']
const DAY_TONE: Record<string, string> = { ...TONE, empty: 'bg-amber-50 text-amber-700' }
const readClosed = () => { try { return new Set<string>(JSON.parse(localStorage.getItem(CLOSED_KEY) || '[]')) } catch { return new Set<string>() } }

function Curtain({ open, children }: { open: boolean; children: ReactNode }) {
  const [phase, setPhase] = useState<'open' | 'closed' | 'moving'>(open ? 'open' : 'closed')
  if (phase !== 'moving' && (phase === 'open') !== open) setPhase('moving')
  return (
    <div onTransitionEnd={e => { if (e.target === e.currentTarget) setPhase(open ? 'open' : 'closed') }}
      className={`grid transition-[grid-template-rows] duration-300 ease-out ${open ? 'grid-rows-[1fr]' : 'grid-rows-[0fr]'}`}>
      {/* clipped only while it moves or is shut, so the drag outlines around the cards stay whole; shut — the posts unmount */}
      <div className={`min-h-0 ${phase === 'open' ? '' : 'overflow-hidden'}`}>{phase !== 'closed' && children}</div>
    </div>
  )
}

// owner 27.10: «удерживаю карточку ролика донора и хочу, чтобы из него сделалась карусель на другом аккаунте… менять
// местами» — a post dragged onto another swaps their donors, each slot keeps its format; onto an empty slot it moves.
// A YouTube donor makes either format; an Instagram carousel has no video, a reel does not go to the carousel mode.
const fits = (s: Slot, kind: string) => s.kind === kind || s.donor?.platform === 'youtube'
const canDrop = (from: Slot | null, to: Slot) => !!from && from.release !== to.release
  && (to.donor_id ? !!to.swappable && fits(from, to.kind) && fits(to, from.kind) : !!to.droppable && fits(from, to.kind))
const KIND_OF: Record<string, string> = { video: 'ролика', carousel: 'карусели' }
const KIND_AS: Record<string, string> = { video: 'роликом', carousel: 'каруселью' }
const slotLabel = (s: Slot) => `@${s.nick} · ${s.kind === 'carousel' ? 'карусель' : 'ролик'} ${new Date(`${s.date}T12:00:00+03:00`)
  .toLocaleDateString('ru-RU', { timeZone: 'Europe/Moscow', day: 'numeric', month: 'long' })}${s.time ? ` ${s.time}` : ''}`
type DragProps = { onDragStart: (e: DragEvent<HTMLElement>) => void; onDragEnd: () => void }

// The gift as the bot sends it: [name](link) as a link, **bold**, ``` blocks as code — not raw markdown.
function inline(line: string, key: string) {
  const out: (string | JSX.Element)[] = []
  let last = 0
  for (const m of line.matchAll(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|\*\*([^*]+)\*\*/g)) {
    out.push(line.slice(last, m.index))
    out.push(m[1] ? <a key={`${key}-${m.index}`} href={safe(m[2])} target="_blank" rel="noopener noreferrer" className="font-medium text-blue-600 hover:underline">{m[1]}</a>
      : <b key={`${key}-${m.index}`}>{m[3]}</b>)
    last = (m.index || 0) + m[0].length
  }
  out.push(line.slice(last))
  return out
}

function GiftText({ text }: { text: string }) {
  const parts = text.split(/```[a-z]*\n?([\s\S]*?)```/g)
  return (
    <div className="space-y-1.5 text-sm text-gray-800">
      {parts.map((part, i) => i % 2
        ? <pre key={i} className="whitespace-pre-wrap rounded-md bg-white/80 px-2 py-1.5 font-mono text-xs text-gray-700">{part.trim()}</pre>
        : part.trim() && <p key={i} className="whitespace-pre-line">{part.trim().split('\n').map((line, j) => <span key={j}>{j ? '\n' : ''}{inline(line, `${i}-${j}`)}</span>)}</p>)}
    </div>
  )
}

// owner 27.10: «при нажатии на нашу карусель/видео открывалось в полный экран для просмотра»
function Viewer({ post, start, onClose }: { post: Post; start: number; onClose: () => void }) {
  const [i, setI] = useState(start)
  const n = post.slides.length
  const go = (d: number) => setI(v => (v + d + n) % n)
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
      else if (n > 1 && e.key === 'ArrowLeft') go(-1)
      else if (n > 1 && e.key === 'ArrowRight') go(1)
    }
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    window.addEventListener('keydown', key)
    return () => { window.removeEventListener('keydown', key); document.body.style.overflow = overflow }
  }, [n, onClose])
  const stop = (e: { stopPropagation: () => void }) => e.stopPropagation()
  const arrow = 'absolute top-1/2 grid size-12 -translate-y-1/2 place-items-center rounded-full bg-white/15 text-white hover:bg-white/30'
  return createPortal(
    <div role="dialog" aria-modal="true" onClick={onClose} className="fixed inset-0 z-50 flex flex-col items-center justify-center gap-3 bg-black/90">
      <button onClick={onClose} aria-label="Закрыть" className="absolute right-4 top-4 grid size-10 place-items-center rounded-full bg-white/15 text-white hover:bg-white/30"><X className="size-5" /></button>
      {post.video
        ? <video src={post.video} poster={post.cover || undefined} controls autoPlay playsInline onClick={stop} className="aspect-[9/16] h-[min(92vh,163vw)] rounded-lg bg-black object-contain" />
        : n && picture(post.slides[i]) ? <img key={post.slides[i]} src={post.slides[i]} alt="" onClick={stop} className="aspect-[4/5] h-[min(88vh,115vw)] rounded-lg bg-black object-contain" />
        : n ? <video key={post.slides[i]} src={post.slides[i]} autoPlay muted playsInline onClick={stop} className="aspect-[4/5] h-[min(88vh,115vw)] rounded-lg bg-black object-contain" />
        : post.cover && <img src={post.cover} alt="" onClick={stop} className="max-h-[92vh] max-w-[92vw] rounded-lg object-contain" />}
      {!post.video && n > 1 && <>
        <button onClick={e => { stop(e); go(-1) }} aria-label="Предыдущий слайд" className={`${arrow} left-4`}><ChevronLeft className="size-6" /></button>
        <button onClick={e => { stop(e); go(1) }} aria-label="Следующий слайд" className={`${arrow} right-4`}><ChevronRight className="size-6" /></button>
        <span onClick={stop} className="rounded-full bg-white/15 px-3 py-1 text-sm font-medium tabular-nums text-white">{i + 1} / {n}</span>
      </>}
    </div>,
    document.body,
  )
}

// owner 28.10 «панель лагает»: the cards load small frames (≈20 KB) instead of the files (0.3–4 MB each, 18 MB a screen);
// the full files play in the viewer. `end` — a video's last frame: a carousel slide after its animation.
const small = (url: string, end = false) =>
  url.replace('/plan/media/', '/plan/thumb/') + (end ? (url.includes('?') ? '&' : '?') + 'end=true' : '')
// owner 28.10 «как у Кирилла»: the carousel cover is a picture (slide-01.jpg), the other slides videos
const picture = (url: string) => /\.(jpe?g|png)(\?|$)/i.test(url)

function Slides({ slides, cover, onOpen }: { slides: string[]; cover?: string | null; onOpen: (i: number) => void }) {
  const [i, setI] = useState(0)
  const [live, setLive] = useState(false)
  if (!slides.length) return cover ? <button onClick={() => onOpen(0)} title="Открыть на весь экран" className="size-full cursor-zoom-in"><img src={small(cover)} alt="" className="size-full object-cover" /></button> : null
  const go = (d: number) => { setLive(true); setI((i + d + slides.length) % slides.length) }
  return (
    <div className="relative size-full">
      <button onClick={() => onOpen(i)} onMouseEnter={() => setLive(true)} title="Открыть на весь экран" className="size-full cursor-zoom-in">
        {/* owner 27.10: «карусели идут на повторе и не успеваешь прочесть» — a slide plays its animation once and stays;
            28.10: until hovered or flipped the card shows the finished slide (its last frame), not the 42 s file */}
        {live && !picture(slides[i])
          ? <video key={slides[i]} src={slides[i]} poster={small(slides[i], true)} autoPlay muted playsInline className="size-full object-cover" />
          : <img src={small(slides[i], true)} alt="" className="size-full object-cover" />}
      </button>
      <button onClick={() => go(-1)} aria-label="Предыдущий слайд" className="absolute left-0.5 top-1/2 grid size-6 -translate-y-1/2 place-items-center rounded-full bg-white/85 text-gray-800 shadow hover:bg-white"><ChevronLeft className="size-3.5" /></button>
      <button onClick={() => go(1)} aria-label="Следующий слайд" className="absolute right-0.5 top-1/2 grid size-6 -translate-y-1/2 place-items-center rounded-full bg-white/85 text-gray-800 shadow hover:bg-white"><ChevronRight className="size-3.5" /></button>
      <span className="absolute bottom-1 left-1/2 -translate-x-1/2 rounded-full bg-black/60 px-1.5 py-0.5 text-[10px] font-medium tabular-nums text-white">{i + 1} / {slides.length}</span>
    </div>
  )
}

// Our video small (the donor picture is gone — owner 20.11); a click opens it full screen.
function ResultPane({ s }: { s: Slot }) {
  const Icon = s.kind === 'carousel' ? GalleryHorizontalEnd : Film
  const p = s.post
  const [open, setOpen] = useState<number | null>(null)
  return (
    // carousel slides are 4:5 (1080×1350), videos 9:16
    <div className={`relative w-[104px] shrink-0 overflow-hidden rounded-lg bg-gray-100 text-gray-400 ${s.kind === 'carousel' ? 'h-[130px]' : 'h-[185px]'}`}>
      {p?.video ? (
        <button onClick={() => setOpen(0)} title="Смотреть на весь экран" className="group relative size-full cursor-zoom-in bg-black">
          <img src={small(p.cover || p.video)} alt="" className="size-full object-cover" />
          <span className="absolute left-1/2 top-1/2 grid size-9 -translate-x-1/2 -translate-y-1/2 place-items-center rounded-full bg-black/55 text-white group-hover:bg-black/75"><Play className="ml-0.5 size-4 fill-current" /></span>
        </button>
      ) : p && (p.slides.length || p.cover) ? <Slides slides={p.slides} cover={p.cover} onOpen={setOpen} />
        : <div className="grid size-full place-items-center" title={s.state_text}><Icon className="size-5" /></div>}
      {p && open !== null && <Viewer post={p} start={open} onClose={() => setOpen(null)} />}
    </div>
  )
}

const titleOf = (s: Slot) => s.post?.youtube?.title || s.topic || s.donor?.title || ''

// owner 20.11: several posts an account a day (16:00, 18:00, 20:00) — the day shows them by time; the API sends them sorted
const byTime = (slots: Slot[]) => {
  const out: [string, Slot[]][] = []
  for (const s of slots) {
    const t = s.time || ''
    const g = out.find(x => x[0] === t)
    if (g) g[1].push(s)
    else out.push([t, [s]])
  }
  return out
}
const postsWord = (n: number) => {
  const d = n % 10, h = n % 100
  return d === 1 && h !== 11 ? 'пост' : d >= 2 && d <= 4 && (h < 12 || h > 14) ? 'поста' : 'постов'
}

// owner 25.11: «в карточке оставлять оценку ролику 1-10» — the owner's own score, kept by the order; a click on the
// chosen number takes it back. Publishing does not look at it.
const SCORE_TONE = (n: number) => n <= 4 ? 'bg-red-500 text-white' : n <= 6 ? 'bg-amber-500 text-white' : 'bg-emerald-600 text-white'
function Rating({ s, onRate }: { s: Slot; onRate: (s: Slot, score: number | null) => Promise<boolean> }) {
  const [pending, setPending] = useState<number | null | undefined>(undefined)
  const saved = s.rating ?? null
  useEffect(() => { if (pending !== undefined && saved === pending) setPending(undefined) }, [saved, pending])
  const value = pending === undefined ? saved : pending
  const pick = async (n: number) => {
    const next = value === n ? null : n
    setPending(next)
    if (!await onRate(s, next)) setPending(undefined)
  }
  return (
    <div className="mt-2.5 border-t border-gray-100 pt-2">
      <p className="mb-1 flex items-center text-[11px] text-gray-400">Оценка{value ? <span className="ml-1 font-semibold tabular-nums text-gray-700">{value}/10</span> : ''}</p>
      <div role="radiogroup" aria-label="Оценка ролику от 1 до 10" className="flex gap-0.5">
        {Array.from({ length: 10 }, (_, i) => i + 1).map(n => (
          <button key={n} role="radio" aria-checked={value === n} onClick={() => pick(n)}
            title={value === n ? 'Снять оценку' : `Оценить на ${n} из 10`}
            className={`h-5 min-w-0 flex-1 rounded text-[10px] font-medium tabular-nums transition-colors ${value === n ? SCORE_TONE(n)
              : value && n < value ? 'bg-gray-200 text-gray-600 hover:bg-gray-300' : 'bg-gray-50 text-gray-400 hover:bg-gray-200 hover:text-gray-700'}`}>{n}</button>
        ))}
      </div>
    </div>
  )
}

function PostCard({ s, textsOpen, onTexts, onRemove, onApprove, onRate, onRemake, drag }: {
  s: Slot; textsOpen: boolean; onTexts: (s: Slot) => void; onRemove: (s: Slot) => void; onApprove: (s: Slot, on: boolean) => void
  onRate: (s: Slot, score: number | null) => Promise<boolean>; onRemake: (s: Slot) => void; drag: DragProps
}) {
  const KindIcon = s.kind === 'carousel' ? GalleryHorizontalEnd : Film
  const kindName = s.kind === 'carousel' ? 'Карусель' : 'Ролик'
  // the header and the picture are the grip; the texts stay selectable
  const grip = s.swappable ? { draggable: true, ...drag, title: 'Зажми и перетащи на другой пост — поменяются местами' } : {}
  const header = (
    <div {...grip} className={`flex items-center gap-1.5 text-xs text-gray-500 ${s.swappable ? 'cursor-grab active:cursor-grabbing' : ''}`}>
      {s.swappable && <GripVertical className="-ml-1 size-3.5 shrink-0 text-gray-300" />}
      <span className="min-w-0 truncate text-[13px] font-semibold text-gray-900" title={`@${s.nick}`}>@{s.nick}</span>
      <span className="ml-auto inline-flex shrink-0 items-center gap-1 tabular-nums" title={kindName}><KindIcon className="size-3.5 text-gray-400" />{s.time}</span>
      {s.removable && <button onClick={() => onRemove(s)} title="Убрать из плана — соберу замену из базы доноров" aria-label="Убрать"
        className="-mr-1 grid size-6 shrink-0 place-items-center rounded-md text-gray-300 hover:bg-red-50 hover:text-red-600"><Trash2 className="size-3.5" /></button>}
    </div>
  )
  if (!s.donor_id) return (
    <div className="h-full rounded-xl border border-dashed border-amber-300 bg-amber-50/60 p-3">
      {header}
      <p className="mt-2 text-sm font-medium text-amber-800">{s.state === 'none' ? 'Ещё не разложено' : 'Нет донора'}</p>
      <p className="mt-0.5 text-xs text-gray-500">{s.state === 'none' ? 'Сеть разложит этот день в течение часа.' : 'Добавь ссылку в «Базе доноров» — встанет сюда и соберётся. Или перетащи сюда другой пост.'}</p>
    </div>
  )
  const p = s.post
  const title = titleOf(s)
  // «одобрен — выйдет в своё время» repeats the green «Одобрено» below — the badge stays for every other state
  const badge = !(s.approved && s.group === 'ready')
  return (
    <div className={`flex h-full flex-col rounded-xl border bg-white p-3 transition-shadow ${textsOpen ? 'border-blue-300 ring-2 ring-blue-200'
      : s.group === 'review' ? 'border-amber-300 ring-1 ring-amber-100' : 'border-gray-200'}`}>
      {header}
      {title && <p className="mt-1.5 line-clamp-3 text-[13px] font-semibold leading-snug text-gray-900" title={title}>{title}</p>}
      {s.error && <p className="mt-1 line-clamp-2 text-[11px] text-red-600" title={s.error}>{s.error}</p>}
      <div className="mt-2.5 flex flex-1 gap-2.5">
        <div {...grip}><ResultPane s={s} /></div>
        <div className="flex min-w-0 flex-1 flex-col items-start gap-1.5">
          {badge && <span className={`rounded-md px-1.5 py-0.5 text-[11px] font-medium leading-tight ${TONE[s.group || ''] || 'bg-gray-100 text-gray-700'}`}>{s.state_text}</span>}
          {p?.word && <span className="max-w-full truncate rounded-md bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-800" title={`Слово «${p.word}» → подарок в директ`}>«{p.word}»</span>}
          {s.donor?.variant && <span className="rounded-md bg-violet-50 px-1.5 py-0.5 text-[11px] font-medium leading-tight text-violet-700" title="Этот донор уже стоит у другого аккаунта — здесь свой крючок и подача">Вариант для 2-го</span>}
          <button onClick={() => onTexts(s)} aria-expanded={textsOpen} title="Подписи Instagram и YouTube, подарок, донор"
            className="mt-auto inline-flex items-center gap-0.5 text-xs font-medium text-blue-600 hover:underline">
            Тексты<ChevronDown className={`size-3.5 transition-transform ${textsOpen ? 'rotate-180' : ''}`} />
          </button>
          {s.approvable && !s.approved && <button onClick={() => onApprove(s, true)}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2 py-1 text-xs font-medium text-white hover:bg-emerald-700"><ThumbsUp className="size-3.5" />Одобрить</button>}
          {s.approved && <span className="inline-flex items-center gap-1 rounded-lg bg-emerald-50 px-2 py-1 text-xs font-medium text-emerald-700"><Check className="size-3.5" />Одобрено</span>}
          {s.approved && s.approvable && <button onClick={() => onApprove(s, false)} className="text-[11px] text-gray-400 hover:text-gray-700">Снять одобрение</button>}
          {!s.approvable && !s.approved && !s.remaking && !['publishing', 'published'].includes(s.state) && <span className="text-[11px] leading-tight text-gray-400">Одобрить — когда соберётся</span>}
          {/* owner 25.11: «кнопку чтобы можно было отправить ролик полностью на переделку» */}
          {s.remakeable && <button onClick={() => onRemake(s)} title="Собрать ролик заново с нуля: тот же донор — новый сценарий, голос и графика"
            className="inline-flex items-center gap-1 text-[11px] font-medium text-gray-500 hover:text-orange-700"><RotateCcw className="size-3" />Переделать</button>}
        </div>
      </div>
      {s.rateable && <Rating s={s} onRate={onRate} />}
    </div>
  )
}

function Block({ label, tone = 'plain', children }: { label: string; tone?: 'plain' | 'gift'; children: ReactNode }) {
  return (
    <div className={`min-w-0 rounded-lg p-3 ${tone === 'gift' ? 'bg-amber-50' : 'bg-white ring-1 ring-gray-200'}`}>
      <p className={`mb-1.5 text-[11px] font-semibold uppercase tracking-wide ${tone === 'gift' ? 'text-amber-700' : 'text-gray-400'}`}>{label}</p>
      {children}
    </div>
  )
}

// The texts of one post under the day's row: captions, the gift, the donor, links.
function TextsPanel({ s, onClose }: { s: Slot; onClose: () => void }) {
  const p = s.post
  const d = s.donor
  const link = safe(d?.url)
  const donorText = [d?.author, d?.title].filter(Boolean).join(' · ') || 'Донор'
  const yt = p?.youtube
  return (
    <div className="rounded-xl border border-blue-200 bg-blue-50/40 p-4">
      <div className="mb-3 flex flex-wrap items-start gap-x-4 gap-y-2">
        <p className="min-w-0 flex-1 text-sm text-gray-500"><span className="font-semibold text-gray-900">@{s.nick}</span>
          {` · ${s.kind === 'carousel' ? 'Карусель' : 'Ролик'}${s.time ? ` · ${s.time}` : ''}`}
          {titleOf(s) && <> — <span className="font-semibold text-gray-900">{titleOf(s)}</span></>}</p>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
          {link ? <a href={link} target="_blank" rel="noopener noreferrer" title={donorText} className="inline-flex max-w-[320px] items-center gap-1 font-medium text-gray-600 hover:text-gray-900">
            <span className="truncate">Донор: {donorText}</span><ExternalLink className="size-3 shrink-0" /></a>
            : d && <span className="max-w-[320px] truncate text-gray-500" title={donorText}>Донор: {donorText}</span>}
          {(s.links || []).map(l => <a key={l.url} href={safe(l.url)} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-blue-600 hover:underline">{PLATFORM[l.platform] || l.platform}<ExternalLink className="size-3" /></a>)}
          {s.order && <a href={s.order.href} className="font-medium text-gray-600 hover:text-gray-900">Открыть заказ</a>}
          <button onClick={onClose} aria-label="Скрыть тексты" title="Скрыть тексты" className="grid size-7 place-items-center rounded-md text-gray-400 hover:bg-white hover:text-gray-700"><X className="size-4" /></button>
        </div>
      </div>
      {p ? (
        <div className="grid gap-3 md:grid-cols-3">
          <Block label="Подпись Instagram">
            {p.instagram ? <p className="whitespace-pre-line text-sm text-gray-800">{p.instagram.caption}</p> : <p className="text-xs text-gray-400">Нет подписи</p>}
          </Block>
          <Block label="YouTube Shorts">
            {yt ? <>
              {yt.title && <p className="mb-1.5 text-sm font-semibold text-gray-900">{yt.title}</p>}
              <p className="whitespace-pre-line text-sm text-gray-800">{[yt.description, (yt.hashtags || []).map(h => `#${h}`).join(' ')].filter(Boolean).join('\n\n')}</p>
            </> : <p className="text-xs text-gray-400">Нет описания</p>}
          </Block>
          <Block tone="gift" label={p.word ? `Слово «${p.word}» → подарок в директ` : 'Подарок'}>
            {s.gift ? <GiftText text={s.gift} /> : <p className="text-xs text-amber-800">{s.group === 'ready' ? 'Текст подарка в заказе не найден — открой заказ.' : 'Подарок появится, когда пост соберётся.'}</p>}
          </Block>
        </div>
      ) : (
        <p className="text-xs text-gray-500">{s.group === 'queued' ? 'Ждёт своей очереди на сборку — сначала собираются ближайшие дни.'
          : s.group === 'making' ? 'Собирается. Здесь появятся ролик или слайды, подписи и подарок.' : 'Текстов пока нет.'}</p>
      )}
    </div>
  )
}

// keeps the last shown post while the curtain slides shut
function DayTexts({ slot, onClose }: { slot: Slot | null; onClose: () => void }) {
  const last = useRef<Slot | null>(null)
  if (slot) last.current = slot
  return <Curtain open={!!slot}>{last.current && <div className="pt-3"><TextsPanel s={last.current} onClose={onClose} /></div>}</Curtain>
}

export function PlanPage() {
  const { data, error, reload } = usePoll<Plan>('/network/plan', 15000)
  const { confirm, dialog } = useConfirm()
  const [dragged, setDragged] = useState<Slot | null>(null)
  const [over, setOver] = useState<string | null>(null)
  const [closed, setClosed] = useState(readClosed)
  const [texts, setTexts] = useState<string | null>(null)
  if (!data) return error ? <div className="p-8"><Panel title="Контент-план"><p className="text-sm text-gray-500">План недоступен: {error}. Повторим через 15 секунд.</p></Panel></div> : <Loading text="Собираем контент-план…" />
  const c = data.counts
  const approve = async (s: Slot, on: boolean) => {
    try {
      await api('/network/plan/approve', { method: 'POST', body: JSON.stringify({ release: s.release, donor: s.donor_id, on }) })
      toast.success(on ? 'Одобрено — выйдет в своё время (время уже прошло — выйдет сразу)' : 'Одобрение снято — пост не выйдет, пока не одобришь')
      reload()
    } catch (e: any) { toast.error(e.message || 'Не получилось') }
  }
  const rate = async (s: Slot, score: number | null) => {
    try {
      await api('/network/plan/rate', { method: 'POST', body: JSON.stringify({ release: s.release, donor: s.donor_id, score }) })
      reload()
      return true
    } catch (e: any) { toast.error(e.message || 'Оценка не сохранилась'); return false }
  }
  const remove = (s: Slot) => confirm({
    title: 'Убрать пост из плана?', action: 'Убрать', danger: true,
    text: `Он не выйдет. ${['starting', 'producing'].includes(s.state) ? 'Сборка остановится, заказ уйдёт в корзину. ' : s.order ? 'Заказ уйдёт в корзину. ' : ''}Сеть возьмёт следующего донора из базы и соберёт замену на этот же день (ролик — пара часов, карусель — минут 15). Этого донора сеть больше не возьмёт.`,
    run: async () => {
      try {
        await api('/network/plan/remove', { method: 'POST', body: JSON.stringify({ release: s.release, donor: s.donor_id }) })
        toast.success('Убрал — сейчас поставлю следующего донора и соберу замену')
        reload()
      } catch (e: any) { toast.error(e.message || 'Не получилось') }
    },
  })
  // owner 25.11: «отправить ролик полностью на переделку» — same donor and slot, made again from zero
  const remake = (s: Slot) => confirm({
    title: 'Переделать ролик с нуля?', action: 'Переделать', danger: true,
    text: `${slotLabel(s)}. Тот же донор, но всё заново: сценарий, голос, раскадровка и графика. ${s.order ? 'Нынешний заказ уйдёт в корзину' + (['starting', 'producing'].includes(s.state) ? ' (сборка остановится)' : '') + '. ' : ''}${s.approved ? 'Одобрение снимется — одобришь новый, когда соберётся. ' : ''}Запущу сразу: займёт около 5–6 часов, а если все аккаунты Claude заняты — подождёт первый свободный.`,
    run: async () => {
      try {
        await api('/network/plan/remake', { method: 'POST', body: JSON.stringify({ release: s.release, donor: s.donor_id }) })
        toast.success('Отправил на переделку — карточка обновится через минуту')
        reload()
      } catch (e: any) { toast.error(e.message || 'Не получилось') }
    },
  })
  const swap = (a: Slot, b: Slot) => {
    // owner 22.11 «готовый ролик ушёл в корзину»: one account and format — the made post moves with its donor
    const same = a.account === b.account && a.kind === b.kind
    const made = same && [a, b].some(s => s.donor_id && !['planned', 'failed', 'skipped'].includes(s.state))
    const built = [a, b].filter(s => s.donor_id && s.state !== 'planned').length
    const text = b.donor_id ? [
      `${slotLabel(a)} ⇄ ${slotLabel(b)}.`,
      same ? 'Посты поменяются местами.' : a.kind === b.kind ? 'Доноры поменяются местами — каждый выйдет у другого аккаунта.'
        : `Донор ${KIND_OF[a.kind]} станет ${KIND_AS[b.kind]} у @${b.nick}, а донор ${KIND_OF[b.kind]} — ${KIND_AS[a.kind]} у @${a.nick}.`,
      built ? made ? 'Собранное переедет вместе с донором — заново собирать не буду.' : `${built === 2 ? 'Оба поста уже собирались' : 'Один из постов уже собирался'} — собранное уйдёт в корзину, соберу заново.` : 'Оба соберутся в свою очередь.',
    ] : [
      `${slotLabel(a)} → пустой слот ${slotLabel(b)}.`,
      a.kind === b.kind ? 'Донор переедет туда.' : `Донор ${KIND_OF[a.kind]} станет там ${KIND_AS[b.kind]}.`,
      'На старое место сеть возьмёт следующего донора из базы.',
      built ? made ? 'Собранное переедет вместе с донором — заново собирать не буду.' : 'Собранное уйдёт в корзину, соберу заново.' : '',
    ]
    if (!made && (a.approved || b.approved)) text.push('Одобрение снимется — одобришь заново, когда соберётся.')
    confirm({
      title: b.donor_id ? 'Поменять посты местами?' : 'Переставить пост?', action: b.donor_id ? 'Поменять местами' : 'Переставить',
      text: text.filter(Boolean).join(' '),
      run: async () => {
        try {
          await api('/network/plan/swap', { method: 'POST', body: JSON.stringify({ a: a.release, a_donor: a.donor_id, b: b.release, b_donor: b.donor_id || null }) })
          toast.success('Переставляю — карточки обновятся через минуту')
          reload()
        } catch (e: any) { toast.error(e.message || 'Не получилось') }
      },
    })
  }
  const dragFor = (s: Slot): DragProps => ({
    onDragStart: e => {
      const card = e.currentTarget.closest('[data-post]')
      if (card instanceof HTMLElement) e.dataTransfer.setDragImage(card, 60, 30)
      e.dataTransfer.effectAllowed = 'move'
      e.dataTransfer.setData('text/plain', s.release)
      setTimeout(() => setDragged(s))   // after the browser took the drag image
    },
    onDragEnd: () => { setDragged(null); setOver(null) },
  })
  const zone = (s: Slot) => {
    const ok = canDrop(dragged, s)
    return {
      'data-post': s.release,
      onDragOver: (e: DragEvent<HTMLDivElement>) => { if (!ok) return; e.preventDefault(); e.dataTransfer.dropEffect = 'move'; if (over !== s.release) setOver(s.release) },
      onDragLeave: (e: DragEvent<HTMLDivElement>) => { if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(o => o === s.release ? null : o) },
      onDrop: (e: DragEvent<HTMLDivElement>) => {
        e.preventDefault()
        const from = dragged
        setDragged(null); setOver(null)
        if (from && canDrop(from, s)) swap(from, s)
      },
      className: `rounded-xl transition ${!dragged ? '' : dragged.release === s.release ? 'opacity-50'
        : !ok ? 'opacity-40' : over === s.release ? 'outline-2 outline-offset-2 outline-blue-500' : 'outline-2 outline-offset-2 outline-dashed outline-blue-300'}`,
    }
  }
  const tiles: [string, string, number][] = [
    ...(data.require_approval ? [['review', 'Ждут одобрения', c.review || 0] as [string, string, number]] : []),
    ['ready', data.require_approval ? 'Одобрено' : 'Готово к выходу', c.ready || 0], ['making', 'Собирается', c.making || 0],
    ['queued', 'В очереди', c.queued || 0], ['out', 'Вышло', c.out || 0],
  ]
  const keepClosed = (next: Set<string>) => {
    setClosed(next)
    try { localStorage.setItem(CLOSED_KEY, JSON.stringify(data.days.map(d => d.date).filter(x => next.has(x)))) } catch {}
  }
  const toggle = (date: string) => { const next = new Set(closed); if (!next.delete(date)) next.add(date); keepClosed(next) }
  const allClosed = data.days.length > 0 && data.days.every(d => closed.has(d.date))
  const dayLabel: Record<string, string> = {
    problem: 'Проблема', review: 'Ждут одобрения', empty: 'Без донора', removing: 'Убираю', making: 'Собирается',
    queued: 'В очереди', ready: data.require_approval ? 'Одобрено' : 'Готово', out: 'Вышло',
  }
  const tally = (slots: Slot[]) => {
    const n: Record<string, number> = {}
    for (const s of slots) { const g = s.donor_id ? s.group || 'problem' : 'empty'; n[g] = (n[g] || 0) + 1 }
    return DAY_GROUPS.filter(g => n[g]).map(g => [g, n[g]] as const)
  }
  const showTexts = (s: Slot) => setTexts(t => t === s.release ? null : s.release)
  return (
    // wider than the other pages: on a 1920 screen a day of six posts stays one row
    <div className="mx-auto w-full max-w-[1720px] px-8 py-7">
      {dialog}
      <PageHeader title="Контент-план"
        actions={data.days.length > 1 && <Button size="sm" variant="outline" onClick={() => keepClosed(allClosed ? new Set() : new Set(data.days.map(d => d.date)))}>
          {allClosed ? <><ChevronsUpDown />Открыть все дни</> : <><ChevronsDownUp />Скрыть все дни</>}</Button>}
        subtitle={data.require_approval
          ? `Сеть собирает посты на ${data.plan_days} ${daysWord(data.plan_days)} вперёд. Выходит только то, что ты одобрил: «Одобрить» — выйдет в своё время, корзина — соберу замену из базы доноров. «Тексты» открывают подписи и подарок. Пост можно зажать и перетащить на другой — поменяются местами.`
          : `Сеть собирает посты на ${data.plan_days} ${daysWord(data.plan_days)} вперёд и выкладывает сама в своё время. Не понравился пост — корзина, соберу замену из базы доноров. «Тексты» открывают подписи и подарок. Пост можно зажать и перетащить на другой — поменяются местами.`} />
      {!data.running && <p className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
        Сеть остановлена: посты не собираются и не выходят. Запуск — Сеть аккаунтов → «Запустить».</p>}
      <div className={`mb-6 grid grid-cols-2 gap-4 ${data.require_approval ? 'lg:grid-cols-5' : 'lg:grid-cols-4'}`}>
        {tiles.map(([key, label, n]) => (
          <div key={key} className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
            <p className="text-sm text-gray-500">{label}</p>
            <p className="mt-2 text-2xl font-semibold tabular-nums text-gray-900">{n}<span className="text-base font-normal text-gray-400"> из {data.total}</span></p>
          </div>
        ))}
      </div>
      {(c.problem || c.empty) ? <p className="mb-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
        {[c.problem ? `Не собралось или не вышло: ${c.problem}` : '', c.empty ? `Без донора: ${c.empty} ${postsWord(c.empty)} — добавь ссылки в «Базе доноров»` : ''].filter(Boolean).join(' · ')}</p> : null}
      {data.days.length ? (
        <div className="flex flex-col gap-3">
          {data.days.map((d, i) => {
            const open = !closed.has(d.date)
            const shown = d.slots.find(s => s.release === texts) || null
            return (
              <section key={d.date} className="rounded-xl border border-gray-200 bg-white shadow-sm">
                {/* a post dragged over a shut day opens it, so it can be dropped there */}
                <button onClick={() => toggle(d.date)} onDragEnter={() => { if (dragged && !open) toggle(d.date) }} aria-expanded={open}
                  title={open ? 'Скрыть день под шторку' : 'Открыть день'} className="group flex w-full flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3 text-left">
                  <span className="flex items-center gap-2">
                    <ChevronDown className={`size-4 shrink-0 text-gray-400 transition-transform duration-300 group-hover:text-gray-700 ${open ? '' : '-rotate-90'}`} />
                    <span className="text-sm font-semibold text-gray-900">{weekday(d.date, i)}</span>
                  </span>
                  <span className="ml-auto flex flex-wrap gap-1.5">
                    {tally(d.slots).map(([g, n]) => <span key={g} className={`rounded-md px-2 py-0.5 text-[11px] font-medium tabular-nums ${DAY_TONE[g] || 'bg-gray-100 text-gray-700'}`}>{dayLabel[g]} · {n}</span>)}
                  </span>
                </button>
                <Curtain open={open}>
                  <div className="px-4 pb-4">
                    {/* owner 20.11 «три героини… 16 18 и 20»: the day's posts grouped by their time, a group per row part */}
                    {d.slots.length
                      ? <div className="flex flex-wrap gap-x-8 gap-y-4">{byTime(d.slots).map(([t, group]) => (
                          <div key={t || 'none'} className="min-w-0">
                            <p className="mb-1.5 text-xs font-semibold tabular-nums text-gray-500">{t ? `${t} · ${group.length} ${postsWord(group.length)}` : 'Без времени'}</p>
                            <div className="flex flex-wrap gap-3">{group.map(s => <div key={s.release} className="flex w-[226px] flex-col *:grow"><div {...zone(s)}>
                              <PostCard s={s} textsOpen={texts === s.release} onTexts={showTexts} onRemove={remove} onApprove={approve} onRate={rate} onRemake={remake} drag={dragFor(s)} /></div></div>)}</div>
                          </div>))}</div>
                      : <p className="text-sm text-gray-500">Нет активных аккаунтов с расписанием.</p>}
                    <DayTexts slot={shown} onClose={() => setTexts(null)} />
                  </div>
                </Curtain>
              </section>
            )
          })}
        </div>
      ) : <EmptyState title="План пуст" description="Подключи аккаунт в «Сети аккаунтов» — сеть разложит неделю и начнёт собирать посты." icons={[CalendarDays, Film, GalleryHorizontalEnd]} />}
    </div>
  )
}
