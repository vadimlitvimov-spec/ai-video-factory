// Owner 2026-10-28: «сделай в панели публикации отдельный режим для канала… связка агентов… контент-план по публикациям».
// The crab's week in the Telegram channel «AI Factory Channel»: each post as it will look in Telegram, «Одобрить» — out at
// its time, «Переписать» with a wish, «Другая тема», «Прислать мне» (a preview in the owner's Telegram); the radar of the
// reference channels and the factory journal the crab writes its stories from.
// Owner 2026-11-18: «кидаю ссылку на пост или переношу из радара — ничего не происходит» — «Пост по ссылке»: a link
// (pasted, dropped from the radar or «Пост по нему» on a radar item) becomes a post at once, outside the week.
import { useState, type DragEvent, type JSX } from 'react'
import { toast } from 'sonner'
import { Check, ExternalLink, ImageOff, ImagePlus, Link2, Megaphone, NotebookPen, PenLine, Radar, Send, Shuffle, Sparkles, ThumbsUp } from 'lucide-react'
import { usePoll } from '@/lib/hooks'
import { api } from '@/lib/api'
import { Loading, PageHeader, Panel, useConfirm } from '@/components/page'
import { EmptyState } from '@/components/empty-state'

interface Post {
  id: string; date: string; time: string; rubric: string; rubric_name: string; rubric_used?: string | null; kind: string
  state: string; group: string; state_text: string; version: number; topic?: string | null; angle?: string | null
  text?: string | null; cover?: string | null; poll?: { question: string; options: string[] } | null
  sources: { title: string; url: string }[]; error?: string | null; link?: string | null; wish?: string | null
  approved: boolean; approvable: boolean; editable: boolean; rerollable: boolean; sendable: boolean; sent_me_at?: string | null
  split?: boolean; extra?: boolean; source_url?: string | null; note?: string | null
  // 18.11 the cover: a heroine + the material's screenshot; it can be switched off — the post then goes as plain text
  has_cover?: boolean; cover_off?: boolean; coverable?: boolean; girl?: string | null; shot_url?: string | null
}
interface Channel {
  enabled: boolean; require_approval: boolean; comments: boolean; reactions: boolean; lead_hours: number; schedule_text?: string
  days: { date: string; posts: Post[] }[]; counts: Record<string, number>; links?: Post[]
  radar: { at?: string | null; items: { channel: string; url: string; date: string; views: number; lift: number; text: string }[]; errors: string[] }
  journal: { unused: number; total: number; recent: { at: string; text: string; used: boolean }[] }
}

const TONE: Record<string, string> = {
  review: 'bg-amber-100 text-amber-800', ready: 'bg-emerald-100 text-emerald-700', making: 'bg-violet-100 text-violet-700',
  queued: 'bg-blue-50 text-blue-700', out: 'bg-gray-900 text-white', problem: 'bg-red-100 text-red-700',
}
const safe = (v?: string | null) => { try { const u = new URL(v || ''); return ['http:', 'https:'].includes(u.protocol) ? u.href : '' } catch { return '' } }
const host = (v?: string | null) => { try { const u = new URL(safe(v)); return u.hostname.replace('www.', '') + (u.pathname.length > 1 ? u.pathname : '') } catch { return v || '' } }
const BARE_LINK = /^(?:https?:\/\/)?(?:[\w-]+\.)+[a-z]{2,}(?:\/\S*)?$/i
// a radar item or a link dragged from anywhere: text/uri-list first (its # lines are comments), then plain text
const dropped = (e: DragEvent) => (e.dataTransfer.getData('text/uri-list').split('\n').map(s => s.trim()).find(s => s && !s.startsWith('#'))
  || e.dataTransfer.getData('text/plain').trim())
type Act = (path: string, body: Record<string, unknown>, ok: string) => Promise<boolean>
const weekday = (date: string) => {
  const text = new Date(`${date}T12:00:00+03:00`).toLocaleDateString('ru-RU', { timeZone: 'Europe/Moscow', weekday: 'long', day: 'numeric', month: 'long' })
  const today = new Date().toLocaleDateString('sv-SE', { timeZone: 'Europe/Moscow' })
  return text.charAt(0).toUpperCase() + text.slice(1) + (date === today ? ' · сегодня' : '')
}

// The post's markup as Telegram shows it: **bold**, `code`, '> ' quotes, ``` blocks.
function inline(line: string, key: string) {
  const out: (string | JSX.Element)[] = []
  let last = 0
  for (const m of line.matchAll(/\*\*([^*]+)\*\*|`([^`]+)`/g)) {
    out.push(line.slice(last, m.index))
    out.push(m[1] ? <b key={`${key}-${m.index}`}>{m[1]}</b> : <code key={`${key}-${m.index}`} className="rounded bg-gray-100 px-1 font-mono text-[13px]">{m[2]}</code>)
    last = (m.index || 0) + m[0].length
  }
  out.push(line.slice(last))
  return out
}

function TgText({ text }: { text: string }) {
  const blocks: JSX.Element[] = []
  let quote: string[] = [], pre: string[] | null = null, para: string[] = []
  const flushPara = () => { if (para.length) { blocks.push(<p key={blocks.length} className="whitespace-pre-line">{para.map((l, i) => <span key={i}>{i ? '\n' : ''}{inline(l, `${blocks.length}-${i}`)}</span>)}</p>); para = [] } }
  const flushQuote = () => { if (quote.length) { blocks.push(<blockquote key={blocks.length} className="whitespace-pre-line rounded border-l-[3px] border-sky-500 bg-sky-50 py-1 pl-2.5 pr-2">{quote.map((l, i) => <span key={i}>{i ? '\n' : ''}{inline(l, `q${blocks.length}-${i}`)}</span>)}</blockquote>); quote = [] } }
  for (const line of text.split('\n')) {
    if (line.trim().startsWith('```')) {
      if (pre === null) { flushPara(); flushQuote(); pre = [] } else { blocks.push(<pre key={blocks.length} className="whitespace-pre-wrap rounded-md bg-gray-100 px-2.5 py-2 font-mono text-[13px]">{pre.join('\n')}</pre>); pre = null }
      continue
    }
    if (pre !== null) { pre.push(line); continue }
    if (line.startsWith('> ')) { flushPara(); quote.push(line.slice(2)); continue }
    flushQuote()
    if (!line.trim()) { flushPara(); continue }
    para.push(line)
  }
  flushPara(); flushQuote()
  return <div className="space-y-2 text-[15px] leading-snug text-gray-900">{blocks}</div>
}

function Preview({ p }: { p: Post }) {
  if (!p.text && !p.poll) return (
    <div className="grid h-40 place-items-center rounded-xl bg-[#9fb7c9]/30 px-4 text-center text-xs text-gray-500">
      {p.group === 'queued' ? 'Краб напишет этот пост примерно за полтора дня до выхода.' : p.group === 'making' ? 'Краб пишет пост — минут 5–10.' : p.state_text}
    </div>
  )
  return (
    <div className="rounded-xl bg-[#9fb7c9] p-3">
      <div className="overflow-hidden rounded-xl bg-white shadow-sm">
        {p.cover && !p.cover_off && <img src={p.cover} alt="" loading="lazy" className="block w-full" />}
        <div className="px-3 pb-2 pt-2">
          <p className="mb-1 text-sm font-semibold text-sky-600">AI Factory Channel</p>
          {p.text && <TgText text={p.text} />}
          {p.poll && <div className={p.text ? 'mt-3 border-t border-gray-100 pt-2' : ''}>
            <p className="text-[15px] font-semibold">{p.poll.question}</p>
            <p className="mb-1 text-xs text-gray-400">Анонимный опрос</p>
            {p.poll.options.map(o => <p key={o} className="flex items-center gap-2 py-1 text-sm"><span className="size-4 rounded-full border-2 border-gray-300" />{o}</p>)}
          </div>}
          <p className="text-right text-xs text-gray-400">{p.time}</p>
        </div>
      </div>
    </div>
  )
}

function PostCard({ p, act }: { p: Post; act: Act }) {
  const [writing, setWriting] = useState(false)
  const [wish, setWish] = useState('')
  const { confirm, dialog } = useConfirm()
  return (
    <div className={`flex h-full flex-col rounded-xl border bg-white p-4 ${p.group === 'review' ? 'border-amber-300 ring-1 ring-amber-100' : 'border-gray-200'}`}>
      {dialog}
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-gray-500"><span className="font-semibold text-gray-900">{p.extra ? `${p.date.slice(8, 10)}.${p.date.slice(5, 7)} ${p.time}` : p.time}</span> · {p.rubric_name}
          {p.rubric_used && <span className="text-gray-400" title="Для этой рубрики не нашлось материала — краб взял другую"> → {p.rubric_used}</span>}</p>
        <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${TONE[p.group] || 'bg-gray-100 text-gray-700'}`}>{p.state_text}</span>
      </div>
      {p.extra && p.source_url && <a href={safe(p.source_url)} target="_blank" rel="noopener noreferrer"
        className="mb-2 inline-flex max-w-full items-center gap-1 truncate text-xs font-medium text-blue-600 hover:underline"><Link2 className="size-3.5 shrink-0" /><span className="truncate">{host(p.source_url)}</span></a>}
      {p.extra && p.note && <p className="mb-2 line-clamp-2 text-xs text-gray-500"><span className="font-medium text-gray-700">Что взять:</span> {p.note}</p>}
      {p.topic && <p className="mb-2 line-clamp-2 text-xs text-gray-500"><span className="font-medium text-gray-700">Тема:</span> {p.topic}</p>}
      <Preview p={p} />
      {p.has_cover && p.cover_off && <p className="mt-2 text-xs text-gray-500">Выйдет без обложки — одним текстом.</p>}
      {p.has_cover && !p.cover_off && p.shot_url && <p className="mt-2 truncate text-xs text-gray-400">Скриншот на обложке: <a href={safe(p.shot_url)} target="_blank" rel="noopener noreferrer" className="text-blue-600 hover:underline">{host(p.shot_url)}</a></p>}
      {p.split && p.state === 'ready' && <p className="mt-2 text-xs text-amber-700">Текст длиннее 1024 знаков — не влезет в подпись к картинке и выйдет двумя сообщениями. Нажми «Переписать» → «короче», и выйдет одним постом.</p>}
      {p.error && <p className="mt-2 text-xs text-red-600">{p.error}</p>}
      {p.wish && p.state !== 'ready' && <p className="mt-2 text-xs text-violet-700">Твоё пожелание: {p.wish}</p>}
      {p.sources.length > 0 && <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-xs">
        <span className="text-gray-400">Источники:</span>
        {p.sources.map(s => <a key={s.url} href={safe(s.url)} target="_blank" rel="noopener noreferrer" title={s.title} className="inline-flex items-center gap-0.5 text-blue-600 hover:underline">{new URL(safe(s.url) || 'https://x').hostname.replace('www.', '')}<ExternalLink className="size-3" /></a>)}
      </div>}
      {writing && <div className="mt-3">
        <textarea value={wish} onChange={e => setWish(e.target.value)} rows={3} placeholder="Что поменять: короче, другой заголовок, больше цифр, убрать шутку…"
          className="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm focus:border-blue-400 focus:outline-none" />
        <div className="mt-2 flex gap-2">
          <button disabled={!wish.trim()} onClick={async () => { if (await act('/network/channel/rewrite', { id: p.id, version: p.version, wish }, 'Переписываю — новый вариант появится минут через 10')) { setWriting(false); setWish('') } }}
            className="rounded-lg bg-blue-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-40">Переписать</button>
          <button onClick={() => setWriting(false)} className="text-sm text-gray-500 hover:text-gray-800">Отмена</button>
        </div>
      </div>}
      <div className="mt-auto flex flex-wrap items-center gap-3 border-t border-gray-100 pt-3 text-xs">
        {p.approvable && !p.approved && <button onClick={() => act('/network/channel/approve', { id: p.id, version: p.version, on: true }, p.extra ? 'Одобрено — выкладываю в канал' : 'Одобрено — выйдет в своё время (если время прошло — сразу)')}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-700"><ThumbsUp className="size-4" />Одобрить</button>}
        {p.approved && <span className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-50 px-3 py-1.5 text-sm font-medium text-emerald-700"><Check className="size-4" />Одобрено</span>}
        {p.approved && p.approvable && <button onClick={() => act('/network/channel/approve', { id: p.id, version: p.version, on: false }, 'Одобрение снято')} className="text-gray-400 hover:text-gray-700">Снять</button>}
        {p.editable && !writing && <button onClick={() => setWriting(true)} className="inline-flex items-center gap-1 text-gray-600 hover:text-gray-900"><PenLine className="size-3.5" />Переписать</button>}
        {p.rerollable && <button onClick={() => confirm({ title: 'Другая тема?', action: 'Взять другую тему',
          text: 'Краб выкинет эту тему и напишет в этот слот новый пост той же рубрики. Одобрение, если было, снимется.',
          run: async () => { await act('/network/channel/reroll', { id: p.id, version: p.version }, 'Беру другую тему — новый пост появится минут через 10') } })}
          className="inline-flex items-center gap-1 text-gray-600 hover:text-gray-900"><Shuffle className="size-3.5" />Другая тема</button>}
        {p.coverable && <button onClick={() => act('/network/channel/cover', { id: p.id, on: !!p.cover_off }, p.cover_off ? 'Обложка вернулась — выйдет с ней' : 'Выйдет без обложки — одним текстом')}
          className="inline-flex items-center gap-1 text-gray-600 hover:text-gray-900">{p.cover_off ? <><ImagePlus className="size-3.5" />С обложкой</> : <><ImageOff className="size-3.5" />Без обложки</>}</button>}
        {p.sendable && <button onClick={() => act('/network/channel/send', { id: p.id }, 'Отправил тебе в Телеграм (бот сети)')} className="inline-flex items-center gap-1 text-gray-600 hover:text-gray-900"><Send className="size-3.5" />Прислать мне</button>}
        {p.link && <a href={safe(p.link)} target="_blank" rel="noopener noreferrer" className="ml-auto inline-flex items-center gap-1 font-medium text-blue-600 hover:underline">Открыть в канале<ExternalLink className="size-3" /></a>}
      </div>
    </div>
  )
}

function Journal({ data, act }: { data: Channel['journal']; act: Act }) {
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const isLink = BARE_LINK.test(text.trim())
  return (
    <Panel title="Журнал цеха" description={`Настоящие истории для рубрик «Из цеха» и «Посчитали» — краб берёт их в день своей рубрики. Неиспользованных: ${data.unused} из ${data.total}.`}>
      <textarea value={text} onChange={e => setText(e.target.value)} rows={3} placeholder="Что случилось в цехе: что сломалось или получилось, цифры, чем кончилось. Краб превратит это в пост."
        className="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm focus:border-blue-400 focus:outline-none" />
      {isLink && <p className="mt-1 text-xs text-amber-700">Это ссылка, а не история. Ссылку вставь в «Пост по ссылке» выше — краб напишет по ней пост сразу.</p>}
      <button disabled={busy || isLink || text.trim().length < 20} onClick={async () => {
        setBusy(true)
        try { if (await act('/network/channel/story', { text }, 'Записал в журнал — краб возьмёт в ближайший пост «Из цеха»')) setText('') } finally { setBusy(false) }
      }}
        className="mt-2 inline-flex items-center gap-1.5 rounded-lg bg-gray-900 px-3 py-1.5 text-sm font-medium text-white hover:bg-gray-700 disabled:opacity-40"><NotebookPen className="size-4" />Подкинуть историю крабу</button>
      <div className="mt-4 space-y-2">
        {data.recent.map((x, i) => <p key={i} className="text-xs text-gray-600"><span className={`mr-1.5 rounded px-1.5 py-0.5 text-[10px] font-medium ${x.used ? 'bg-gray-100 text-gray-500' : 'bg-emerald-50 text-emerald-700'}`}>{x.used ? 'рассказана' : 'ждёт'}</span>{x.text.slice(0, 160)}{x.text.length > 160 ? '…' : ''}</p>)}
      </div>
    </Panel>
  )
}

function RadarPanel({ data, act, taken }: { data: Channel['radar']; act: Act; taken: Set<string> }) {
  const [busy, setBusy] = useState('')
  return (
    <Panel title="Радар" description={data.at ? `Что сейчас разгоняют каналы-ориентиры: подъём — во сколько раз пост набрал больше просмотров, чем обычно у канала. «Пост по нему» или перетащи пост в «Пост по ссылке» — краб напишет свой. Обновлён ${new Date(data.at).toLocaleString('ru-RU', { timeZone: 'Europe/Moscow', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}.` : 'Обновится в течение пары минут.'}>
      <div className="space-y-2.5">
        {data.items.slice(0, 8).map(x => (
          <div key={x.url} draggable onDragStart={e => { e.dataTransfer.setData('text/uri-list', x.url); e.dataTransfer.setData('text/plain', x.url); e.dataTransfer.effectAllowed = 'copy' }}
            className="group flex cursor-grab gap-3 rounded-lg p-1.5 hover:bg-gray-50 active:cursor-grabbing">
            <span className="w-12 shrink-0 text-right text-sm font-semibold tabular-nums text-gray-900">{x.lift.toFixed(1)}×</span>
            <a href={safe(x.url)} target="_blank" rel="noopener noreferrer" draggable={false} className="min-w-0 flex-1">
              <span className="block text-[11px] font-medium text-gray-400">@{x.channel} · {x.views.toLocaleString('ru-RU')} просм.</span>
              <span className="line-clamp-2 text-xs text-gray-700">{x.text}</span></a>
            {taken.has(x.url)
              ? <span className="shrink-0 self-center text-[11px] font-medium text-violet-700">в работе</span>
              : <button disabled={busy === x.url} onClick={async () => { setBusy(x.url); try { await act('/network/channel/link', { url: x.url }, 'Взял пост из радара — краб пишет свой, минут 5–10. Он появится в «Пост по ссылке»') } finally { setBusy('') } }}
                className="shrink-0 self-center rounded-md border border-gray-200 px-2 py-1 text-[11px] font-medium text-gray-700 hover:border-blue-300 hover:text-blue-700 disabled:opacity-40">Пост по нему</button>}
          </div>
        ))}
        {!data.items.length && <p className="text-sm text-gray-500">Пока пусто.</p>}
      </div>
    </Panel>
  )
}

function LinkPanel({ links, act }: { links: Post[]; act: Act }) {
  const [url, setUrl] = useState('')
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [over, setOver] = useState(false)
  const send = async () => {
    setBusy(true)
    try { if (await act('/network/channel/link', { url, wish: note }, 'Взял ссылку — краб пишет пост, минут 5–10. Он появится здесь')) { setUrl(''); setNote('') } } finally { setBusy(false) }
  }
  return (
    <div onDragOver={e => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; setOver(true) }}
      onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }}
      onDrop={e => { e.preventDefault(); setOver(false); const v = dropped(e); if (v) { setUrl(v); toast.success('Ссылка вставлена — нажми «Написать пост»') } }}
      className={`mb-6 rounded-xl transition ${over ? 'outline-2 outline-offset-2 outline-blue-500' : ''}`}>
      <Panel title="Пост по ссылке" description="Кинь ссылку на пост в Телеграме или статью — или перетащи сюда пост из Радара. Краб прочитает её и сразу напишет свой пост, минут 5–10. Готовый появится здесь: «Одобрить» — выйдет в канал сразу, «Переписать» — с твоим пожеланием.">
        <div className="flex flex-col gap-2 lg:flex-row">
          <input value={url} onChange={e => setUrl(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && url.trim() && !busy) send() }}
            placeholder={over ? 'Отпусти — вставлю ссылку' : 'https://t.me/канал/123 или адрес статьи'} inputMode="url"
            className="min-w-0 flex-1 rounded-lg border border-gray-200 px-3 py-2 text-sm focus:border-blue-400 focus:outline-none" />
          <button disabled={busy || !url.trim()} onClick={send}
            className="inline-flex shrink-0 items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-40"><Sparkles className="size-4" />{busy ? 'Отправляю…' : 'Написать пост'}</button>
        </div>
        <textarea value={note} onChange={e => setNote(e.target.value)} rows={2} placeholder="Что взять или как подать — необязательно. Если ссылка закрытая или не открывается, вставь сюда текст поста."
          className="mt-2 w-full rounded-lg border border-gray-200 px-3 py-2 text-sm focus:border-blue-400 focus:outline-none" />
        {links.length > 0 && <div className="mt-4 grid gap-4 lg:grid-cols-2">{links.map(p => <PostCard key={p.id} p={p} act={act} />)}</div>}
      </Panel>
    </div>
  )
}

export function ChannelPage() {
  const { data, error, reload } = usePoll<Channel>('/network/channel', 15000)
  if (!data) return error ? <div className="p-8"><Panel title="Канал"><p className="text-sm text-gray-500">Канал недоступен: {error}. Повторим через 15 секунд.</p></Panel></div> : <Loading text="Открываем канал…" />
  const act = async (path: string, body: Record<string, unknown>, ok: string) => {
    try { await api(path, { method: 'POST', body: JSON.stringify(body) }); toast.success(ok); reload(); return true }
    catch (e: any) { toast.error(e.message || 'Не получилось'); return false }
  }
  const c = data.counts
  const tiles: [string, string, number][] = [['review', 'Ждут одобрения', c.review || 0], ['ready', 'Одобрено', c.ready || 0],
    ['making', 'Пишется', c.making || 0], ['queued', 'В очереди', c.queued || 0], ['out', 'Вышло', c.out || 0]]
  return (
    <div className="mx-auto w-full max-w-[1400px] px-8 py-7">
      <PageHeader title="Канал «AI Factory Channel»"
        subtitle={`Краб ведёт канал: ${data.schedule_text || 'по сетке рубрик'}. Агенты пишут пост примерно за ${Math.round(data.lead_hours)} ч до выхода — по радару, журналу цеха и своим прогонам, а по твоей ссылке — сразу. Выходит только одобренное: «Одобрить» — выйдет в своё время, «Переписать» — с твоим пожеланием, «Другая тема» — новый пост в этот слот, «Прислать мне» — предпросмотр в твой Телеграм.`} />
      {!data.enabled && <p className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">Режим канала выключен: посты не пишутся и не выходят.</p>}
      {(!data.reactions || !data.comments) && <p className="mb-4 rounded-lg border border-sky-200 bg-sky-50 px-4 py-3 text-sm text-sky-800">
        В канале {!data.reactions && 'выключены реакции'}{!data.reactions && !data.comments && ' и '}{!data.comments && 'нет комментариев'} — краб зовёт читателей голосовать опросами. Включишь в настройках канала — скажи, и краб начнёт звать в комментарии и ставить реакции.</p>}
      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-5">
        {tiles.map(([key, label, n]) => (
          <div key={key} className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
            <p className="text-sm text-gray-500">{label}</p>
            <p className="mt-2 text-2xl font-semibold tabular-nums text-gray-900">{n}</p>
          </div>
        ))}
      </div>
      <LinkPanel links={data.links || []} act={act} />
      <div className="mb-6 grid gap-4 lg:grid-cols-2">
        <RadarPanel data={data.radar} act={act} taken={new Set((data.links || []).filter(p => ['planned', 'making', 'ready'].includes(p.state)).map(p => p.source_url || ''))} />
        <Journal data={data.journal} act={act} />
      </div>
      {data.days.length ? (
        <div className="flex flex-col gap-4">
          {data.days.map(d => (
            <Panel key={d.date} title={weekday(d.date)}>
              <div className="grid gap-4 lg:grid-cols-2">{d.posts.map(p => <PostCard key={p.id} p={p} act={act} />)}</div>
            </Panel>
          ))}
        </div>
      ) : <EmptyState title="Неделя ещё не разложена" description="Через пару минут краб разложит неделю по рубрикам." icons={[Megaphone, Radar, NotebookPen]} />}
    </div>
  )
}
