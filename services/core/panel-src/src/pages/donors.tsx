// Owner 2026-10-23: «база видео в панели, туда ссылки идут + сам добавляю понравившиеся» — the donor feed's cards
// for 14 days, the owner's own links (straight into the network's queue, first, no check) and who took what.
// «База на неделю сразу — я бы их отсматривал заодно и убирал лишнее» — «Неделя»: the donors laid out by day.
// Owner 2026-10-28: «оценка — прошёл он мою проверку или нет, и чтобы он использовался как донор только после моего
// одобрения» — «На проверке»: «Прошёл» / «Не прошёл» on each feed card.
// Owner 2026-11-06: «чтобы один донор с его темой мог пойти на все 5 аватаров… в базу доноров в кнопку» — «На все 5».
import { useState, type FormEvent } from 'react'
import { toast } from 'sonner'
import { Check, Database, EyeOff, Film, GalleryHorizontalEnd, Link2, Loader2, Plus, Undo2, Users, X } from 'lucide-react'
import { usePoll } from '@/lib/hooks'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Loading, PageHeader, Panel, useConfirm } from '@/components/page'
import { FilterTabs } from '@/components/filter-tabs'
import { EmptyState } from '@/components/empty-state'
import { PickBox, SelectButton, SelectionBar, pickOf, useSelection, type CardPick } from '@/components/selection'

interface Donor {
  id: string; url: string; platform: string; kind: string; source: 'manual' | 'feed'; title?: string; note?: string
  author?: string; added_at?: string; published_at?: string; views?: number; likes?: number; total?: number; duration?: number | null
  verdict?: string; picture?: string; hook?: string; gift_idea?: string; status: string; status_text: string; queue?: number
  removable?: boolean; restorable?: boolean; thumb?: boolean; trusted?: string; rank?: number; useful_s?: number; cta_at?: number | null
  pain?: number; pain_kind?: string | null; pain_line?: string; solution_line?: string; duplicate_of?: string | null
  approvable?: boolean; approved?: boolean; unapprovable?: boolean
  everywhere?: boolean; spreadable?: boolean; spread_of?: number; spread_done?: number
}
interface DonorList { items: Donor[]; counts: Record<string, number>; manual: number; running: boolean; source: string; days: number; approval?: boolean }
interface Slot {
  account: string; nick: string; kind: string; time?: string; state: string; state_text: string; removable?: boolean; deleted?: boolean
  donor?: { id: string; base: string; url?: string; title?: string; author?: string; platform?: string; source?: string; total?: number
    picture?: string; hook?: string; note?: string; views?: number; variant?: boolean; thumb?: boolean; trusted?: string
    rank?: number; as_carousel?: boolean; useful_s?: number; cta_at?: number | null
    pain?: number; pain_kind?: string | null; pain_line?: string; solution_line?: string
    everywhere?: boolean; copy?: number; spread_of?: number; spreadable?: boolean }
}
interface Cover { need: number; planned_days: number; free: number; more_days: number; short_from?: string | null; from_videos?: number; review?: number }
interface Week { days: { date: string; slots: Slot[] }[]; summary: Record<string, Cover>; plan_days: number; accounts: number; running: boolean; source: string; approval?: boolean }

type View = 'week' | 'base'
type Tab = 'all' | 'review' | 'manual' | 'pool' | 'network' | 'owner' | 'other' | 'deleted'
type Kind = 'auto' | 'video' | 'carousel'
// owner 18.11: «добавь ранжировку по количеству просмотров и пусть ещё будет показываться длительность ролика»
type Sort = 'new' | 'views'
const SORT_KEY = 'donors-sort'
const savedSort = (): Sort => { try { return localStorage.getItem(SORT_KEY) === 'views' ? 'views' : 'new' } catch { return 'new' } }
const length = (s?: number | null) => typeof s === 'number' && s > 0
  ? (s < 60 ? `${s} с` : `${Math.floor(s / 60)} мин${s % 60 ? ` ${s % 60} с` : ''}`) : ''

const TONE: Record<string, string> = {
  network: 'bg-violet-100 text-violet-700', owner: 'bg-blue-100 text-blue-700', picked: 'bg-emerald-100 text-emerald-700',
  pool: 'bg-gray-100 text-gray-700', failed: 'bg-red-100 text-red-700', skipped: 'bg-gray-50 text-gray-400', feed: 'bg-gray-50 text-gray-400',
  deleted: 'bg-gray-50 text-gray-500', review: 'bg-amber-100 text-amber-800',
}
const PICTURE: Record<string, [string, string]> = { green: ['🟢', 'картинка годится'], yellow: ['🟡', 'картинка средняя'] }
const day = (v?: string) => {
  const d = v ? new Date(v) : null
  return d && Number.isFinite(d.getTime()) ? d.toLocaleDateString('ru-RU', { timeZone: 'Europe/Moscow', day: 'numeric', month: 'short' }) : ''
}
const num = (v?: number) => typeof v === 'number' ? (v >= 1000 ? `${Math.round(v / 100) / 10} тыс.` : String(v)) : ''
const safe = (v?: string) => { try { const u = new URL(v || ''); return ['http:', 'https:'].includes(u.protocol) ? u.href : '' } catch { return '' } }

function AddLink({ reload }: { reload: () => void }) {
  const [url, setUrl] = useState('')
  const [kind, setKind] = useState<Kind>('auto')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!url.trim()) return
    setBusy(true)
    try {
      await api('/network/donors', { method: 'POST', body: JSON.stringify({ url: url.trim(), kind: kind === 'auto' ? null : kind, note: note.trim() }) })
      toast.success('Ссылка в базе — сеть возьмёт её первой')
      setUrl(''); setNote(''); setKind('auto'); reload()
    } catch (err: any) { toast.error(err.message || 'Не удалось добавить') } finally { setBusy(false) }
  }
  return (
    <Panel title="Добавить свою ссылку" description="Ролик YouTube или пост / рилс Instagram. Без проверки, в очередь сети первой — раньше всех из ленты." className="mb-6">
      <form onSubmit={submit} className="flex flex-col gap-3">
        <div className="flex flex-col gap-3 lg:flex-row">
          <div className="relative flex-1">
            <Link2 className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-gray-400" />
            <Input value={url} onChange={e => setUrl(e.target.value)} placeholder="https://www.youtube.com/shorts/… или https://www.instagram.com/reel/…" className="bg-white pl-9" />
          </div>
          <FilterTabs<Kind> value={kind} onChange={setKind} tabs={[{ id: 'auto', label: 'Сам определит' }, { id: 'video', label: 'Ролик' }, { id: 'carousel', label: 'Карусель' }]} />
        </div>
        <div className="flex flex-col gap-3 lg:flex-row">
          <Input value={note} onChange={e => setNote(e.target.value)} maxLength={300} placeholder="О чём или чем понравился (необязательно — уйдёт сценаристу темой)" className="flex-1 bg-white" />
          <Button type="submit" disabled={busy || !url.trim()} className="bg-blue-600 text-white hover:bg-blue-700">
            {busy ? <Loader2 className="animate-spin" /> : <Plus />}Добавить
          </Button>
        </div>
      </form>
    </Panel>
  )
}

// owner 05.11: «почему в карточках не указывается какая боль и какое решение»
function PainLine({ d }: { d: { pain?: number; pain_kind?: string | null; pain_line?: string; solution_line?: string } }) {
  if (typeof d.pain !== 'number' && !d.solution_line) return null
  return (
    <div className="mt-1.5 space-y-0.5 text-xs">
      {typeof d.pain === 'number' && (d.pain > 0
        ? <p><span className="font-medium text-rose-700">🔥 Боль {d.pain}/2{d.pain_kind ? ` · ${d.pain_kind}` : ''}{d.pain_line ? ':' : ''}</span>{d.pain_line && <span className="text-gray-800"> {d.pain_line}</span>}</p>
        : <p className="text-gray-400">Без массовой боли</p>)}
      {d.solution_line && <p><span className="font-medium text-emerald-700">💡 Решение:</span><span className="text-gray-800"> {d.solution_line}</span></p>}
    </div>
  )
}

// owner 06.11: «чтобы один донор с его темой мог пойти на все 5 аватаров… в базу доноров в кнопку» — the donor first,
// then a copy a day for each other avatar (its own hook); «Снять» takes the copies not started out of the week
const avatarsWord = (n: number) => n % 10 === 1 && n % 100 !== 11 ? 'аватар' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'аватара' : 'аватаров'
type Confirm = ReturnType<typeof useConfirm>['confirm']
function askSpread(confirm: Confirm, reload: () => void, id: string, on: boolean, of: number, review?: boolean) {
  const run = async () => {
    try {
      const r: any = await api('/network/donors/everywhere', { method: 'POST', body: JSON.stringify({ ids: [id], on }) })
      toast.success(on ? `Пойдёт на все ${r.accounts || of} — неделя разложится за минуту` : 'Снял — не начатые копии уйдут из недели')
      reload()
    } catch (e: any) { toast.error(e.message || 'Не получилось') }
  }
  confirm(on ? {
    title: `Отправить на все ${of} ${avatarsWord(of)}?`, action: `На все ${of}`, run,
    text: `Сеть сделает по этому донору ролик для каждого аватара — по одному в день, с ближайшего свободного дня. Тема та же, а крючок, подача и примеры у каждого свои.${review ? ' Карточка заодно пройдёт твою проверку.' : ''} Аватар, у которого этот инструмент уже был за 14 дней, пропустим.`,
  } : {
    title: 'Снять «На все аватары»?', action: 'Снять', run,
    text: 'Копии, которые ещё не начали делать, уйдут из недели — на их место встанут другие доноры. Уже сделанные останутся.',
  })
}

function SpreadBadge({ of, done, copy }: { of?: number; done?: number; copy?: number }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-md bg-fuchsia-50 px-2 py-0.5 font-medium text-fuchsia-700"
      title="Тема донора идёт каждому аватару — по одному в день, у каждого свой крючок и подача">
      <Users className="size-3.5" />На все {of}{typeof done === 'number' ? ` · взяли ${done} из ${of}` : copy ? ` · ${copy}-й из ${of}` : ''}
    </span>
  )
}

function Row({ d, onRemove, onRestore, onApprove, onSpread, pick }: { d: Donor; onRemove: (d: Donor) => void; onRestore: (d: Donor) => void
  onApprove: (d: Donor, on: boolean) => void; onSpread: (d: Donor, on: boolean) => void; pick?: CardPick }) {
  const [broken, setBroken] = useState(false)
  const link = safe(d.url)
  const Icon = d.kind === 'carousel' ? GalleryHorizontalEnd : Film
  const pic = d.picture ? PICTURE[d.picture] : undefined
  return (
    <li onClick={e => { if (pick?.active) { e.preventDefault(); pick.toggle(e.shiftKey) } }}
      className={`group flex gap-4 border-t border-gray-100 py-4 first:border-0 first:pt-0 last:pb-0 ${pick?.active ? 'cursor-pointer' : ''} ${pick?.on ? 'bg-blue-50/60' : ''}`}>
      <div className="w-6 shrink-0 pt-1">{pick && <PickBox pick={pick} />}</div>
      <div className="grid h-24 w-16 shrink-0 place-items-center overflow-hidden rounded-lg bg-gray-100 text-gray-400">
        {d.thumb && !broken
          ? <img src={`/api/network/donors/thumb/${encodeURIComponent(d.id)}`} alt="" loading="lazy" onError={() => setBroken(true)} className="size-full object-cover" />
          : <Icon className="size-5" />}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <p className="min-w-0 text-sm font-medium text-gray-900">{d.title || d.note || d.url}</p>
          <span className={`shrink-0 rounded-md px-2 py-0.5 text-[11px] font-medium ${TONE[d.status] || TONE.pool}`}>{d.status_text}</span>
        </div>
        <p className="mt-0.5 text-xs text-gray-500">
          {[d.author, d.platform === 'instagram' ? 'Instagram' : 'YouTube', d.kind === 'carousel' ? 'карусель' : 'ролик',
            d.kind !== 'carousel' && length(d.duration) && `⏱ ${length(d.duration)}`,
            d.published_at && `вышел ${day(d.published_at)}`, d.views ? `${num(d.views)} просм.` : ''].filter(Boolean).join(' · ')}
        </p>
        {d.source === 'manual' && d.note && d.title && <p className="mt-1 text-xs text-gray-600">Твоя пометка: {d.note}</p>}
        {d.hook && <p className="mt-1 text-xs text-gray-600">Крючок: {d.hook}</p>}
        <PainLine d={d} />
        {d.duplicate_of && <p className="mt-0.5 text-xs text-amber-700" title="Тема уже выходила в сети — на тот же аватар с теми же инструментами сеть её не поставит">⚠ Уже было в сети: {d.duplicate_of}</p>}
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
          {d.source === 'manual'
            ? <span className="rounded-md bg-amber-50 px-2 py-0.5 font-medium text-amber-700">Твоя ссылка{d.queue ? ` · №${d.queue} в очереди` : ''}{d.added_at ? ` · добавлена ${day(d.added_at)}` : ''}</span>
            : d.trusted
              ? <span className="rounded-md bg-teal-50 px-2 py-0.5 font-medium text-teal-700" title="Лучшие ролики канала за месяц, прошедшие проверку ленты">{d.trusted}{d.rank ? ` · №${d.rank} за месяц` : ''}{typeof d.total === 'number' ? ` · 📊 ${d.total}/18` : ''}{d.verdict === 'maybe' ? ' · возможно' : ''}</span>
              : <span className="rounded-md bg-gray-100 px-2 py-0.5 text-gray-600">Лента{typeof d.total === 'number' ? ` · 📊 ${d.total}/18` : ''}{d.verdict === 'maybe' ? ' · возможно' : ''}</span>}
          {pic && <span className="text-gray-500" title={pic[1]}>{pic[0]} {pic[1]}</span>}
          {typeof d.useful_s === 'number' && <span className="rounded-md bg-orange-50 px-2 py-0.5 font-medium text-orange-700" title="Сама тема до своего автора (подписка, канал, подарок) — его не переносим">тема {d.useful_s} с{typeof d.cta_at === 'number' ? ` · дальше своё автора` : ''}</span>}
          {d.gift_idea && <span className="text-gray-500">🎁 {d.gift_idea}</span>}
          {d.approved && <span className="rounded-md bg-emerald-50 px-2 py-0.5 font-medium text-emerald-700">✓ Прошёл проверку</span>}
          {d.everywhere && <SpreadBadge of={d.spread_of} done={d.spread_done} />}
          {link && <a href={link} target="_blank" rel="noopener noreferrer" onClick={e => e.stopPropagation()} className="font-medium text-blue-600 hover:underline">Открыть ↗</a>}
          {d.spreadable && !pick?.active && <button onClick={() => onSpread(d, true)} title="Тема донора уйдёт каждому аватару — по одному в день, у каждого свой крючок"
            className="inline-flex items-center gap-1 rounded-md border border-fuchsia-200 px-2.5 py-1 font-medium text-fuchsia-700 hover:bg-fuchsia-50"><Users className="size-3.5" />На все {d.spread_of}</button>}
          {d.everywhere && !pick?.active && <button onClick={() => onSpread(d, false)} title="Не начатые копии уйдут из недели, сделанные останутся"
            className="inline-flex items-center gap-1 text-gray-400 hover:text-gray-700"><Undo2 className="size-3.5" />Снять «на все»</button>}
          {d.approvable && !pick?.active && <>
            <button onClick={() => onApprove(d, true)} className="inline-flex items-center gap-1 rounded-md bg-emerald-600 px-2.5 py-1 font-medium text-white hover:bg-emerald-700"><Check className="size-3.5" />Прошёл</button>
            <button onClick={() => onRemove(d)} className="inline-flex items-center gap-1 rounded-md border border-gray-200 px-2.5 py-1 font-medium text-gray-600 hover:border-red-200 hover:text-red-600"><X className="size-3.5" />Не прошёл</button>
          </>}
          {d.unapprovable && !pick?.active && <button onClick={() => onApprove(d, false)} title="Карточка снова будет ждать твоей проверки — сеть её не возьмёт"
            className="inline-flex items-center gap-1 text-gray-400 hover:text-gray-700"><Undo2 className="size-3.5" />Снять отметку</button>}
          {d.restorable && !pick?.active && <button onClick={() => onRestore(d)} title={d.status === 'deleted' ? undefined : 'Сеть возьмёт его в очередь, как остальных доноров базы'}
            className="inline-flex items-center gap-1 font-medium text-blue-600 hover:underline"><Undo2 className="size-3.5" />{d.status === 'deleted' ? 'Вернуть' : 'Вернуть в очередь'}</button>}
          {d.removable && !d.approvable && !pick?.active && <button onClick={() => onRemove(d)} className="inline-flex items-center gap-1 text-gray-400 hover:text-red-600"><EyeOff className="size-3.5" />Убрать из базы</button>}
        </div>
      </div>
    </li>
  )
}

const SLOT_TONE: Record<string, string> = {
  planned: 'bg-blue-50 text-blue-700', starting: 'bg-violet-100 text-violet-700', producing: 'bg-violet-100 text-violet-700',
  published: 'bg-emerald-100 text-emerald-700', failed: 'bg-red-100 text-red-700', publish_failed: 'bg-red-100 text-red-700',
}
const daysWord = (n: number) => n % 10 === 1 && n % 100 !== 11 ? 'день' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'дня' : 'дней'
const weekday = (date: string, index: number) => {
  const text = new Date(`${date}T12:00:00+03:00`).toLocaleDateString('ru-RU', { timeZone: 'Europe/Moscow', weekday: 'long', day: 'numeric', month: 'long' })
  return text.charAt(0).toUpperCase() + text.slice(1) + (index === 0 ? ' · сегодня' : index === 1 ? ' · завтра' : '')
}

function SlotCard({ s, many, approval, onRemove, onSpread }: { s: Slot; many: boolean; approval?: boolean; onRemove: (s: Slot) => void
  onSpread: (s: Slot, on: boolean) => void }) {
  const [broken, setBroken] = useState(false)
  const Icon = s.kind === 'carousel' ? GalleryHorizontalEnd : Film
  const head = `${s.kind === 'carousel' ? 'Карусель' : 'Ролик'}${s.time ? ` · ${s.time}` : ''}${many ? ` · @${s.nick}` : ''}`
  const d = s.donor
  if (!d) return (
    <div className={`rounded-lg border border-dashed p-3 ${s.state === 'empty' ? 'border-amber-300 bg-amber-50/60' : 'border-gray-200 bg-gray-50/60'}`}>
      <p className="text-xs font-medium text-gray-500">{head}</p>
      <p className={`mt-1 text-sm font-medium ${s.state === 'empty' ? 'text-amber-800' : 'text-gray-500'}`}>{s.state === 'empty' ? 'Нет донора' : s.state_text}</p>
      <p className="mt-0.5 text-xs text-gray-500">{s.state === 'empty' ? (approval ? 'Отметь «Прошёл» у карточек на проверке («Вся база» → «На проверке») или добавь свою ссылку — встанет сюда.' : 'Добавь ссылку выше — встанет сюда. Или подожди ночную ленту.')
        : s.state === 'none' ? 'Сеть разложит этот день в течение часа.' : ''}</p>
    </div>
  )
  const link = safe(d.url)
  const pic = d.picture ? PICTURE[d.picture] : undefined
  return (
    <div className={`flex gap-3 rounded-lg border p-3 ${d.everywhere ? 'border-fuchsia-200' : d.variant ? 'border-violet-200' : 'border-gray-200'} ${s.deleted ? 'opacity-50' : ''}`}>
      <div className="grid h-20 w-14 shrink-0 place-items-center overflow-hidden rounded-md bg-gray-100 text-gray-400">
        {d.thumb && !broken
          ? <img src={`/api/network/donors/thumb/${encodeURIComponent(d.base)}`} alt="" loading="lazy" onError={() => setBroken(true)} className="size-full object-cover" />
          : <Icon className="size-5" />}
      </div>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs font-medium text-gray-500">{head}</p>
          <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${SLOT_TONE[s.state] || 'bg-gray-100 text-gray-700'}`}>{s.deleted ? 'убран — меняю' : s.state_text}</span>
        </div>
        <p className="mt-1 line-clamp-2 text-sm font-medium text-gray-900">{d.title || d.note || d.url}</p>
        <PainLine d={d} />
        <p className="mt-0.5 text-xs text-gray-500">
          {[d.author, d.platform === 'instagram' ? 'Instagram' : 'YouTube', typeof d.total === 'number' ? `📊 ${d.total}/18` : '',
            pic ? pic[0] : '', d.views ? `${num(d.views)} просм.` : ''].filter(Boolean).join(' · ')}
        </p>
        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
          {d.source === 'manual' && <span className="rounded-md bg-amber-50 px-2 py-0.5 font-medium text-amber-700">Твоя ссылка</span>}
          {d.trusted && <span className="rounded-md bg-teal-50 px-2 py-0.5 font-medium text-teal-700">{d.trusted}{d.rank ? ` · №${d.rank} за месяц` : ''}</span>}
          {typeof d.useful_s === 'number' && <span className="rounded-md bg-orange-50 px-2 py-0.5 font-medium text-orange-700" title="Сама тема до своего автора (подписка, канал, подарок) — его не переносим">тема {d.useful_s} с{typeof d.cta_at === 'number' ? ` · дальше своё автора` : ''}</span>}
          {d.as_carousel && <span className="rounded-md bg-sky-50 px-2 py-0.5 font-medium text-sky-700" title="Каруселей не хватило — карусель сделаем по этому ролику">Карусель из ролика</span>}
          {d.variant && !d.everywhere && <span className="rounded-md bg-violet-50 px-2 py-0.5 font-medium text-violet-700" title="Этот донор уже стоит у другого аккаунта — здесь свой крючок и подача">Вариант для 2-го аккаунта</span>}
          {d.everywhere && <SpreadBadge of={d.spread_of} copy={d.copy} />}
          {link && <a href={link} target="_blank" rel="noopener noreferrer" className="font-medium text-blue-600 hover:underline">Открыть ↗</a>}
          {d.spreadable && <button onClick={() => onSpread(s, true)} title="Тема донора уйдёт каждому аватару — по одному в день, у каждого свой крючок"
            className="inline-flex items-center gap-1 rounded-md border border-fuchsia-200 px-2 py-0.5 font-medium text-fuchsia-700 hover:bg-fuchsia-50"><Users className="size-3.5" />На все {d.spread_of}</button>}
          {d.everywhere && <button onClick={() => onSpread(s, false)} title="Не начатые копии уйдут из недели, сделанные останутся"
            className="inline-flex items-center gap-1 text-gray-400 hover:text-gray-700"><Undo2 className="size-3.5" />Снять «на все»</button>}
          {s.removable && <button onClick={() => onRemove(s)} className="inline-flex items-center gap-1 text-gray-400 hover:text-red-600"><EyeOff className="size-3.5" />Убрать</button>}
        </div>
      </div>
    </div>
  )
}

function WeekView({ week, reload, toReview }: { week: Week | null; reload: () => void; toReview: () => void }) {
  const { confirm, dialog } = useConfirm()
  if (!week) return <Loading text="Раскладываем неделю…" />
  const many = week.accounts > 1
  const remove = (s: Slot) => confirm({
    title: 'Убрать из недели?', action: 'Убрать',
    text: `На его место сеть поставит следующего донора из базы — обычно за минуту.${s.donor?.variant || many ? ' Если этот донор стоит и у другого аккаунта, уйдёт оттуда тоже.' : ''} Сам ролик уйдёт в «Не прошли» — вернуть можно там.`,
    run: async () => {
      try {
        await api('/network/donors/remove', { method: 'POST', body: JSON.stringify({ ids: [s.donor!.base] }) })
        toast.success('Убрал — сейчас поставлю следующего из базы')
        reload()
      } catch (e: any) { toast.error(e.message || 'Не получилось') }
    },
  })
  const spread = (s: Slot, on: boolean) => askSpread(confirm, reload, s.donor!.base, on, s.donor?.spread_of || 0)
  const tile = (kind: string) => {
    const c = week.summary[kind]
    const Icon = kind === 'carousel' ? GalleryHorizontalEnd : Film
    const label = kind === 'carousel' ? 'Карусели' : 'Ролики'
    if (!c?.need) return (
      <div key={kind} className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
        <p className="flex items-center gap-2 text-sm text-gray-500"><Icon className="size-4" />{label}</p>
        <p className="mt-2 text-sm text-gray-500">Нет в расписании аккаунтов.</p>
      </div>
    )
    const ok = !c.short_from
    return (
      <div key={kind} className={`rounded-xl border bg-white p-5 shadow-sm ${ok ? 'border-gray-200' : 'border-amber-300'}`}>
        <p className="flex items-center gap-2 text-sm text-gray-500"><Icon className="size-4" />{label}</p>
        <p className="mt-2 text-2xl font-semibold tabular-nums text-gray-900">{c.planned_days} из {week.plan_days} {daysWord(week.plan_days)}</p>
        <p className="mt-0.5 text-xs text-gray-500">
          {c.free ? `В базе ещё ${c.free} — хватит примерно на ${c.more_days} ${daysWord(c.more_days)} дальше` : kind === 'carousel' && c.from_videos ? `Каруселей в базе нет — дальше карусели из роликов базы (их ${c.from_videos})` : 'В базе больше нет — дальше брать нечего'}
        </p>
        {!ok && <p className="mt-2 text-xs font-medium text-amber-700">С {day(`${c.short_from}T12:00:00+03:00`)} нет донора — {week.approval ? 'отметь «Прошёл» у карточек на проверке или добавь свои ссылки' : 'добавь ссылки в базу'}</p>}
        {!!c.review && <button onClick={toReview} className="mt-2 text-xs font-medium text-blue-600 hover:underline">Ждут твоей проверки: {c.review} — проверить →</button>}
      </div>
    )
  }
  return (
    <>
      {dialog}
      <div className="mb-6 grid gap-4 lg:grid-cols-2">{['video', 'carousel'].map(tile)}</div>
      <div className="flex flex-col gap-4">
        {week.days.map((d, i) => (
          <Panel key={d.date} title={weekday(d.date, i)}>
            {d.slots.length
              ? <div className="grid gap-3 md:grid-cols-2">{d.slots.map(s => <SlotCard key={`${s.account}-${s.kind}`} s={s} many={many} approval={week.approval} onRemove={remove} onSpread={spread} />)}</div>
              : <p className="text-sm text-gray-500">Нет активных аккаунтов с расписанием.</p>}
          </Panel>
        ))}
      </div>
    </>
  )
}

const donorsWord = (n: number) => n % 10 === 1 && n % 100 !== 11 ? 'донор' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'донора' : 'доноров'

export function DonorsPage() {
  const { data, error, reload } = usePoll<DonorList>('/network/donors', 30000)
  const [view, setView] = useState<View>('week')
  const week = usePoll<Week>(view === 'week' ? '/network/donors/week' : null, 15000)
  const [tab, setTab] = useState<Tab>('all')
  const { confirm, dialog } = useConfirm()
  const items = data?.items || []
  const is = (d: Donor, t: Tab) => t === 'deleted' ? d.status === 'deleted' : d.status !== 'deleted' && (t === 'all' || (
    t === 'review' ? d.status === 'review' : t === 'manual' ? d.source === 'manual' : t === 'pool' ? ['pool', 'picked'].includes(d.status)
    : t === 'network' ? d.status === 'network' : t === 'owner' ? d.status === 'owner' : ['skipped', 'feed', 'failed'].includes(d.status)))
  const [sort, setSortState] = useState<Sort>(savedSort)
  const setSort = (s: Sort) => { setSortState(s); try { localStorage.setItem(SORT_KEY, s) } catch { /* private window */ } }
  const filtered = items.filter(d => is(d, tab))
  // «Больше просмотров»: most viewed first, cards without a count at the end (sort is stable — the rest keep their order)
  const shown = sort === 'views' ? [...filtered].sort((a, b) => (b.views ?? -1) - (a.views ?? -1)) : filtered
  // owner 2026-10-23: take a video out of the base (any card but one a network release took), several at once; not for
  // good — «полностью удалять донора не надо»: «Удалённые» → «Вернуть»; the author stays in every list
  // owner 2026-10-26: «возможность восстановить из пропущенных» — «Пропущено» → «Вернуть в очередь» (or out of the base)
  const back = tab === 'deleted'
  const both = tab === 'other'
  const review = tab === 'review'
  const can = (d: Donor) => back ? d.restorable : both ? d.restorable || d.removable : review ? d.approvable : d.removable
  const actionable = shown.filter(can)
  const sel = useSelection(actionable.map(d => d.id))
  if (!data) return error ? <div className="p-8"><Panel title="База доноров"><p className="text-sm text-gray-500">База недоступна: {error}. Повторим через 30 секунд.</p></Panel></div> : <Loading text="Загружаем базу доноров…" />
  const count = (t: Tab) => items.filter(d => is(d, t)).length
  const call = async (path: string, ids: string[], done = 'Вернул в базу', on = true) => {
    if (!ids.length) { toast.error('Среди выбранных таких нет'); return }
    try {
      const r: any = await api(path, { method: 'POST', body: JSON.stringify(path.endsWith('approve') ? { ids, on } : { ids }) })
      if (path.endsWith('restore') || path.endsWith('approve')) toast.success(ids.length > 1 ? `${done}: ${r.restored ?? r.approved ?? r.unapproved}` : done)
      else toast.success(r.kept?.length ? `Убрал: ${r.removed}. Взятых сетью не трогал: ${r.kept.length}` : ids.length > 1 ? `Убрал из базы: ${r.removed}` : 'Убрал из базы — вернуть можно во вкладке «Не прошли»')
      sel.clear(); reload()
    } catch (e: any) { toast.error(e.message || 'Не получилось') }
  }
  const NOTE = 'Сеть не возьмёт этот ролик. Автор остаётся в списках — его новые ролики будут приходить. Вернуть можно во вкладке «Не прошли».'
  // «Не прошёл» on a card waiting for the check: at once, no dialog (dozens a week; «Вернуть» brings it back)
  const remove = (d: Donor) => d.approvable ? call('/network/donors/remove', [d.id]) : confirm({
    title: 'Убрать ролик из базы?', action: 'Убрать', text: NOTE, run: () => call('/network/donors/remove', [d.id]),
  })
  const PASSED = 'Прошёл — сеть возьмёт его в неделю'
  const approve = (d: Donor, on: boolean) => call('/network/donors/approve', [d.id], on ? PASSED : 'Отметку снял — снова ждёт проверки', on)
  const spread = (d: Donor, on: boolean) => askSpread(confirm, () => { sel.clear(); reload() }, d.id, on, d.spread_of || 0, d.approvable)
  const approveSelected = () => call('/network/donors/approve', picked().filter(d => d.approvable).map(d => d.id), 'Прошли проверку')
  const failSelected = () => call('/network/donors/remove', picked().filter(d => d.approvable).map(d => d.id))
  const QUEUED = 'Вернул в очередь сети'
  const restore = (d: Donor) => call('/network/donors/restore', [d.id], d.status === 'deleted' ? undefined : QUEUED)
  const picked = () => shown.filter(d => sel.has(d.id))
  const restoreSelected = () => call('/network/donors/restore', picked().filter(d => d.restorable).map(d => d.id), back ? undefined : QUEUED)
  const removeSelected = () => {
    const ids = picked().filter(d => d.removable).map(d => d.id)
    if (!ids.length) { toast.error('Среди выбранных таких нет'); return }
    confirm({ title: `Убрать из базы ${ids.length} ${donorsWord(ids.length)}?`, action: 'Убрать', text: NOTE.replace('этот ролик', 'эти ролики').replace('Автор остаётся', 'Авторы остаются').replace('его новые', 'их новые'),
      run: () => call('/network/donors/remove', ids) })
  }
  return (
    <div className="mx-auto w-full max-w-[1400px] px-8 py-7">
      {dialog}
      <PageHeader title="База доноров"
        subtitle={view === 'week'
          ? `Сеть заранее раскладывает доноров на ${week.data?.plan_days || 7} ${daysWord(week.data?.plan_days || 7)}. Убери лишнее — на его место встанет следующий из базы.`
          : data.approval
            ? `Карточки ленты за ${data.days} дней и твои ссылки. Сеть берёт сначала твои, потом карточки ленты, которые ты отметил «Прошёл» · обновление каждые 30 секунд`
            : `Карточки ленты за ${data.days} дней и твои ссылки. Сеть берёт сначала твои, потом лучшие из ленты · обновление каждые 30 секунд`}
        actions={<FilterTabs<View> value={view} onChange={v => { sel.clear(); setView(v) }} tabs={[{ id: 'week', label: 'Неделя' }, { id: 'base', label: 'Вся база' }]} />} />
      {!data.running && <p className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
        {view === 'week' ? 'Сеть остановлена: неделя разложена заранее, выпуски пойдут после запуска (Сеть аккаунтов → «Запустить»). Дни, прошедшие до запуска, вернут доноров в базу.'
          : 'Сеть остановлена: ссылки копятся в базе и пойдут в работу после запуска (Сеть аккаунтов → «Запустить»).'}</p>}
      {data.source !== 'feed' && <p className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">Сеть сейчас берёт доноров не из базы, а из своих каналов.</p>}
      <AddLink reload={() => { reload(); if (view === 'week') week.reload() }} />
      {view === 'week' ? <WeekView week={week.data} reload={() => { week.reload(); reload() }} toReview={() => { sel.clear(); setTab('review'); setView('base') }} /> : <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="overflow-x-auto">
          <FilterTabs<Tab> value={tab} onChange={t => { sel.clear(); setTab(t) }} tabs={[
            { id: 'all', label: 'Все', count: count('all') },
            ...(data.approval || count('review') ? [{ id: 'review' as Tab, label: 'На проверке', count: count('review') }] : []),
            { id: 'manual', label: 'Твои', count: count('manual') },
            { id: 'pool', label: 'В очереди', count: count('pool') }, { id: 'network', label: 'Взяла сеть', count: count('network') },
            { id: 'owner', label: 'Взял ты', count: count('owner') }, { id: 'other', label: 'Пропущено', count: count('other') },
            { id: 'deleted', label: 'Не прошли', count: count('deleted') },
          ]} />
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <FilterTabs<Sort> value={sort} onChange={s => { sel.clear(); setSort(s) }} tabs={[{ id: 'new', label: 'Как в ленте' }, { id: 'views', label: 'Больше просмотров' }]} />
          <SelectButton sel={sel} total={actionable.length} />
        </div>
      </div>
      {review && shown.length > 0 && <p className="mb-3 text-sm text-gray-500">Сеть берёт карточку ленты только после твоего «Прошёл» — тогда она встаёт в неделю. «Не прошёл» — сеть её не возьмёт, вернуть можно во вкладке «Не прошли». Можно отметить сразу несколько через «Выбрать».</p>}
      {both && shown.length > 0 && <p className="mb-3 text-sm text-gray-500">Повторы темы, пропущенные тобой в боте, не прошедшие проверку картинки и не получившиеся. «Вернуть в очередь» — сеть возьмёт ролик, как остальных доноров базы.</p>}
      {shown.length
        ? <Panel><ol>{shown.map(d => <Row key={d.id} d={d} onRemove={remove} onRestore={restore} onApprove={approve} onSpread={spread}
            pick={can(d) ? pickOf(sel, d.id) : undefined} />)}</ol></Panel>
        : <EmptyState title="Здесь пока пусто" description={tab === 'manual' ? 'Добавьте ссылку на понравившийся ролик или карусель — сеть возьмёт её первой.'
            : review ? 'Все карточки ленты проверены. Новые придут с недельной лентой.'
            : back ? 'Сюда попадают ролики, не прошедшие проверку или убранные из базы. Их можно вернуть.' : 'Карточки появятся после ночного подбора ленты.'} icons={[Database, Film, GalleryHorizontalEnd]} />}
      <SelectionBar sel={sel} total={actionable.length} noun={donorsWord}>
        {review && <Button size="sm" onClick={approveSelected} className="bg-emerald-600 text-white hover:bg-emerald-700"><Check />Прошли</Button>}
        {review && <Button size="sm" onClick={failSelected} variant="outline"><X />Не прошли</Button>}
        {(back || both) && <Button size="sm" onClick={restoreSelected} className="bg-blue-600 text-white hover:bg-blue-700"><Undo2 />{back ? 'Вернуть в базу' : 'Вернуть в очередь'}</Button>}
        {!back && !review && <Button size="sm" onClick={removeSelected} variant="outline"><EyeOff />Убрать из базы</Button>}
      </SelectionBar>
      </>}
    </div>
  )
}
