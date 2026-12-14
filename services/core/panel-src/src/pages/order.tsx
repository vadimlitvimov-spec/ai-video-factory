import { useState } from 'react'
import { toast } from 'sonner'
import { Download, Film, Image as ImageIcon, Pause, Pin, RotateCcw, Send, Star, Trash2 } from 'lucide-react'
import { usePoll } from '@/lib/hooks'
import { newKey, send } from '@/lib/api'
import { minutes, pct, sizeMb, when } from '@/lib/format'
import { donorGroups } from '@/lib/groups'
import type { Order, OrderItem, OrderList } from '@/lib/types'
import { StatusChip } from '@/components/status-chip'
import { OrderNow } from '@/components/order-now'
import { OrderTracking } from '@/components/order-tracking'
import { StudioBoard } from '@/components/studio-board'
import { SlugCopy } from '@/components/slug-copy'
import { Button } from '@/components/ui/button'
import { Loading, PageHeader, Panel, Rows, backLink, useConfirm } from '@/components/page'

const REVIEW: Record<string, string> = { script: 'Сценарий', prevoice: 'До голоса', content: 'Смысл и речь', visual: 'Картинка и монтаж' }
const blue = 'bg-blue-600 hover:bg-blue-700 text-white'

function Player({ o }: { o: Order }) {
  const [i, setI] = useState(Math.max(0, o.versions.length - 1))
  const v = o.versions[i]
  if (!v) return (
    <div className="relative aspect-[9/16] overflow-hidden rounded-lg bg-zinc-900">
      {o.thumb && <img src={o.thumb.url} alt="" className="absolute inset-0 h-full w-full object-cover opacity-45" />}
      <div className="absolute inset-0 bg-gradient-to-t from-black/95 via-black/45 to-black/10" />
      <div className="absolute inset-x-0 bottom-0 flex flex-col items-center gap-2 p-6 text-center text-white">
        <div className="flex size-11 items-center justify-center rounded-full bg-white/15 backdrop-blur-sm"><Film className="size-5" /></div>
        <p className="text-sm font-medium">Видео появится после проверки и выдачи</p>
        <p className="text-xs text-white/60">Сейчас: {o.current}</p>
      </div>
      {o.thumb?.kind === 'donor' && <span className="absolute top-3 left-3 rounded-md bg-black/60 px-2 py-0.5 text-[11px] text-white/80 backdrop-blur-md">Кадр донора</span>}
    </div>
  )
  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-hidden rounded-lg bg-black">
        <video key={v.url} controls playsInline preload="metadata" src={v.url} poster={v.cover_url} className="block w-full aspect-[9/16] object-contain" />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {o.versions.map((x, k) => (
          <button key={x.url} onClick={() => setI(k)}
            className={`rounded-full px-3 py-1 text-xs border transition ${k === i ? 'bg-gray-900 text-white border-gray-900' : 'bg-white text-gray-600 border-gray-200 hover:border-gray-400'}`}>{x.title}</button>
        ))}
        <span className="ms-auto text-xs text-gray-400">{sizeMb(v.bytes)}</span>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button asChild className={blue}><a href={v.download_url} download><Download />Скачать MP4</a></Button>
        {v.cover_url && <Button asChild variant="outline"><a href={v.cover_url + '&download=true'} download><ImageIcon />Обложка</a></Button>}
      </div>
    </div>
  )
}

// Owner 2026-10-17: the owner's 1–10 mark of the video; 9–10 puts a star on the order's card in the list.
function Rate({ value, busy, rate }: { value: number | null; busy: boolean; rate: (score: number | null) => void }) {
  return (
    <div className="mt-4 border-t border-gray-100 pt-3">
      <div className="mb-2 flex items-center justify-between">
        <p className="text-sm font-medium text-gray-900">Ваша оценка ролика</p>
        {value != null && <button disabled={busy} onClick={() => rate(null)} className="text-xs text-gray-400 hover:text-gray-700">Сбросить</button>}
      </div>
      <div className="grid grid-cols-10 gap-1">
        {Array.from({ length: 10 }, (_, k) => k + 1).map(n => (
          <button key={n} disabled={busy} onClick={() => rate(n)}
            className={`h-8 rounded-md border text-xs font-medium tabular-nums transition ${n === value
              ? (n >= 9 ? 'border-amber-400 bg-amber-400 text-white' : 'border-gray-900 bg-gray-900 text-white')
              : 'border-gray-200 bg-white text-gray-600 hover:border-gray-400'}`}>{n}</button>
        ))}
      </div>
      <p className="mt-2 flex items-center gap-1 text-xs text-gray-400">
        <Star className={`size-3 ${value != null && value >= 9 ? 'fill-amber-400 text-amber-500' : ''}`} />
        {value != null && value >= 9 ? 'На карточке в списке стоит звёздочка' : '9–10 — звёздочка на карточке в списке'}
      </p>
    </div>
  )
}

// <video_id>-<date>-<HHMMSS> is an order from the form; a copy ends in its own tag (fix3, sfx…) — shown as its name.
const copyTag = (x: OrderItem) => {
  const tag = x.slug.slice((x.video_id || '').length + 1).replace(/^\d{8}-/, '')
  return /^\d{6}$/.test(tag) ? '' : tag
}

// The donor's orders (reruns, probes): the list shows one card for them — the main version, else the newest delivered.
function Siblings({ o, items, busy, mark }: { o: Order; items: OrderItem[]; busy: boolean; mark: (on: boolean) => void }) {
  const shown = donorGroups(items)[0]?.lead
  const sorted = [...items].sort((a, b) => (b.delivered_at || b.created_at || '').localeCompare(a.delivered_at || a.created_at || ''))
  return (
    <Panel title={`Версии этого ролика · ${items.length}`} description="В списке заказов — одна карточка: основная версия, а без отметки — последняя выданная.">
      <div className="flex flex-col gap-2">
        {sorted.map(x => (
          <a key={x.slug} href={`#/own-broll/${x.slug}`}
            className={`block rounded-lg border px-3 py-2 transition ${x.slug === o.slug ? 'border-blue-300 bg-blue-50/50' : 'border-gray-200 hover:border-gray-300'}`}>
            <div className="flex flex-wrap items-center gap-1.5">
              <StatusChip state={x.state} />
              {x.main && <span className="inline-flex items-center gap-1 rounded-md bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700"><Pin className="size-3" />основная</span>}
              {!x.main && x.slug === shown?.slug && <span className="rounded-md bg-gray-100 px-2 py-0.5 text-[11px] text-gray-600">в списке</span>}
              {x.rating != null && <span className={`inline-flex items-center gap-0.5 text-[11px] font-medium tabular-nums ${x.rating >= 9 ? 'text-amber-600' : 'text-gray-500'}`}>{x.rating >= 9 && <Star className="size-3 fill-amber-400 text-amber-500" />}{x.rating}/10</span>}
              <span className="font-mono text-[11px] text-gray-400">{copyTag(x)}</span>
              <span className="ms-auto text-xs text-gray-400 whitespace-nowrap">{x.delivered_at ? `выдан ${when(x.delivered_at)}` : `создан ${when(x.created_at)}`}</span>
            </div>
            {x.note && <p className="mt-1 text-xs text-gray-600 line-clamp-2" title={x.note}>{x.note}</p>}
          </a>
        ))}
      </div>
      <div className="mt-3">
        {o.main
          ? <Button variant="outline" disabled={busy} onClick={() => mark(false)}>Снять отметку «основная»</Button>
          : <Button variant="outline" disabled={busy} onClick={() => mark(true)}><Pin />Сделать эту версию основной</Button>}
      </div>
    </Panel>
  )
}

export function OrderPage({ slug }: { slug: string }) {
  const { data: o, reload } = usePoll<Order>('/own-broll/orders/' + encodeURIComponent(slug), 8000)
  const { data: list, reload: reloadList } = usePoll<OrderList>('/own-broll/orders', 30000)
  const [busy, setBusy] = useState(false)
  const [answer, setAnswer] = useState('')
  const [message, setMessage] = useState('')
  const [purgeOk, setPurgeOk] = useState(false)
  const { confirm, dialog } = useConfirm()
  if (!o) return <Loading text="Загружаем заказ…" />

  const act = async (path: string, body: object, done: (r: any) => string, after?: () => void) => {
    setBusy(true)
    try {
      const r: any = await send(`/own-broll/orders/${o.slug}/${path}`, { request_key: newKey(), ...body })
      if (r.ok === false) toast.error(r.error || 'Не выполнено.')
      else { toast.success(done(r)); after ? after() : await reload() }
    } catch (e: any) { toast.error(e.message) } finally { setBusy(false) }
  }
  const running = ['running', 'waiting_chat', 'waiting_limit', 'starting', 'queued'].includes(o.state)
  const canStop = !o.trashed && running
  const canContinue = !o.trashed && ['failed', 'stopped'].includes(o.state)
  const canTrash = !o.trashed && !running
  const week = o.consumption?.windows?.[0]
  const reviews = Object.entries(o.reviews).filter(([, v]) => v)
  const siblings = o.trashed || !o.video_id ? [] : (list?.items || []).filter(x => x.video_id === o.video_id)
  const mark = (on: boolean) => act('main', { on }, () => on ? 'Эта версия теперь основная — её видно в списке заказов' : 'Отметка снята — в списке будет последняя выданная версия',
    () => { reload(); reloadList() })
  const rate = (score: number | null) => act('rating', { score },
    () => score == null ? 'Оценка сброшена' : score >= 9 ? `Оценка ${score} — на карточке звёздочка` : `Оценка ${score} сохранена`,
    () => { reload(); reloadList() })

  return (
    <div className="mx-auto w-full max-w-[1400px] px-8 py-7">
      {dialog}
      <PageHeader back={backLink('#/own-broll', 'Все заказы')}
        title={<span className="text-2xl">{o.title}</span>}
        subtitle={<span className="flex flex-wrap items-center gap-2 text-sm"><StatusChip state={o.state} />{o.progress.done} из {o.progress.total} этапов · {o.author} · создан {when(o.created_at)}{minutes(o.elapsed_minutes) && ` · ${minutes(o.elapsed_minutes)}`}<SlugCopy slug={o.slug} className="text-xs" /></span>}
        actions={<>
          {canStop && <Button variant="outline" disabled={busy} onClick={() => confirm({ title: o.state === 'queued' ? 'Убрать из очереди?' : 'Остановить заказ?', text: 'Оплаченные голос и аватар сохранятся. Продолжить можно позже.', action: o.state === 'queued' ? 'Убрать' : 'Остановить',
            run: () => act('stop', {}, r => r.dequeued ? 'Заказ убран из очереди' : 'Заказ остановлен — оплаченное сохранено') })}><Pause />{o.state === 'queued' ? 'Убрать из очереди' : 'Остановить'}</Button>}
          {canTrash && <Button variant="outline" disabled={busy} onClick={() => confirm({ title: 'Переместить в корзину?', text: 'Заказ пропадёт из списка. Файлы, видео, оплаты и история сохранятся — его можно восстановить.', action: 'В корзину',
            run: () => act('trash', {}, () => 'Заказ перемещён в корзину', () => { location.hash = '#/own-broll' }) })}><Trash2 />В корзину</Button>}
          {o.trashed && <Button className={blue} disabled={busy} onClick={() => act('restore', {}, () => 'Заказ восстановлен')}><RotateCcw />Восстановить</Button>}
        </>} />

      {o.engine !== 'local' && <StudioBoard slug={o.slug} live={running} />}
      {o.engine === 'local' && (o.state === 'failed' || o.state === 'stopped') && <p role="alert" className="mb-4 rounded-lg bg-amber-50 p-4 text-sm text-amber-900">{o.current}</p>}

      <div className="grid grid-cols-1 xl:grid-cols-[400px_minmax(0,1fr)] gap-6 items-start">
        <div className="rounded-xl border border-gray-200 bg-white p-3 shadow-sm">
          <Player o={o} />
          {o.versions.length > 0 && !o.trashed && <Rate value={o.rating} busy={busy} rate={rate} />}
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start min-w-0">
          <div className="flex flex-col gap-6 min-w-0">
            {o.question && (
              <Panel title="Агент ждёт вашего ответа" className="border-amber-300 bg-amber-50/40">
                <p className="whitespace-pre-wrap text-sm text-gray-800 mb-3">{o.question}</p>
                <textarea rows={3} value={answer} onChange={e => setAnswer(e.target.value)} placeholder="Ваш ответ агенту"
                  className="w-full rounded-md border border-gray-200 bg-white px-3 py-2 text-sm outline-none focus-visible:border-blue-500 focus-visible:ring-[3px] focus-visible:ring-blue-500/20" />
                <Button className={`${blue} mt-3`} disabled={busy || !answer.trim()} onClick={() => act('answer', { message: answer.trim() }, r => r.queued ? 'Ответ отправлен — агент продолжит, когда освободится место' : 'Ответ отправлен — агент продолжает')}><Send />Ответить</Button>
              </Panel>
            )}
            {canContinue && (
              <Panel title="Заказ на паузе" description="Можно продолжить с того же места. Сообщение агенту — по желанию.">
                <textarea rows={2} value={message} onChange={e => setMessage(e.target.value)} placeholder="Что изменили за паузу или что поправить"
                  className="w-full rounded-md border border-gray-200 bg-white px-3 py-2 text-sm outline-none focus-visible:border-blue-500 focus-visible:ring-[3px] focus-visible:ring-blue-500/20" />
                <Button className={`${blue} mt-3`} disabled={busy} onClick={() => act('continue', { message: message.trim() }, r => r.queued ? 'Заказ в очереди — продолжит, когда освободится место' : 'Агент продолжает работу')}><RotateCcw />Продолжить</Button>
              </Panel>
            )}
            {o.live && <OrderNow live={o.live} />}
            <Panel title="Этапы"><OrderTracking steps={o.steps} live={['running', 'starting', 'waiting_chat', 'waiting_limit', 'question'].includes(o.state)} /></Panel>
            {o.report && <Panel title={o.engine === 'local' ? 'Текст ролика' : 'Отчёт агента'}><p className="whitespace-pre-wrap text-sm text-gray-700">{o.report}</p></Panel>}
            {o.messages.length > 0 && (
              <details className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
                <summary className="cursor-pointer text-sm font-semibold text-gray-900">Последние сообщения агента · {o.messages.length}</summary>
                <div className="mt-3 space-y-3">{o.messages.map((m, k) => <p key={k} className="whitespace-pre-wrap text-sm text-gray-600">{m}</p>)}</div>
              </details>
            )}
          </div>
          <div className="flex flex-col gap-6 min-w-0">
            {siblings.length > 1 && <Siblings o={o} items={siblings} busy={busy} mark={mark} />}
            <Panel title="Проверки и оплата">
              <Rows rows={[
                ...(reviews.length ? reviews.map(([k, v]) => [REVIEW[k] || k, v, v === 'PASS' ? 'text-emerald-600 font-medium' : 'text-amber-600 font-medium'] as [string, string, string])
                  : [['Проверки', 'ещё не было'] as [string, string]]),
                ...(['voice', 'avatar'] as const).map(k => [k === 'voice' ? 'Голос' : 'Аватар',
                  o.paid[k].succeeded ? 'оплачен' + (o.paid[k].takes > 1 ? ` (${o.paid[k].takes} дубля)` : '') : o.paid[k].takes ? 'в работе' : 'ещё нет'] as [string, string]),
              ]} />
            </Panel>
            <Panel title="Детали">
              <Rows rows={[
                ...(o.presenter ? [['Ведущий', o.presenter.avatar], ['Голос', o.presenter.voice]] as [string, string][] : []),
                ...(week ? [['Расход ChatGPT', `≈ ${pct(week.percent)} недели`]] as [string, string][] : []),
                ...(o.consumption ? [['Агент', `${o.consumption.agent_minutes} мин · ${o.consumption.agent_turns} шагов`]] as [string, string][] : []),
                ['Призыв', o.own_cta],
                ...(o.notes ? [['Пожелания', o.notes]] as [string, string][] : []),
                ...(o.url ? [['Донор', <a className="text-blue-600 hover:underline" href={o.url} target="_blank" rel="noopener noreferrer">{o.video_id} ↗</a>] as [string, React.ReactNode]] : []),
              ]} />
            </Panel>
            {o.trashed && (
              <Panel title="Удалить навсегда" description="Видео, исходник, озвучка и рабочие файлы будут удалены с сервера. Останется короткая запись: что заказано, оплачено и выдано.">
                <label className="flex items-start gap-2 text-sm text-gray-700"><input type="checkbox" className="mt-0.5 size-4 accent-red-600" checked={purgeOk} onChange={e => setPurgeOk(e.target.checked)} />Я понимаю, что восстановить ролик будет нельзя</label>
                <Button className="mt-3 bg-red-600 hover:bg-red-700 text-white" disabled={busy || !purgeOk}
                  onClick={() => act('purge', { confirm: o.slug }, r => `Заказ удалён навсегда${r.freed_mb ? ` · освобождено ${r.freed_mb} МБ` : ''}`, () => { location.hash = '#/own-broll' })}><Trash2 />Удалить навсегда</Button>
              </Panel>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
