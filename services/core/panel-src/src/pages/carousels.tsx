import { useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { CheckCircle2, Copy, Download, GalleryHorizontalEnd, Inbox, Link2, Loader2, Pause, Play, Plus, RotateCcw, Trash2 } from 'lucide-react'
import { usePoll } from '@/lib/hooks'
import { api, newKey, send } from '@/lib/api'
import { when } from '@/lib/format'
import type { Account, OrderState } from '@/lib/types'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { CarouselCard, donorLine, type CarouselItem } from '@/components/order-card'
import { StatusChip } from '@/components/status-chip'
import { OrderTracking } from '@/components/order-tracking'
import { EmptyState } from '@/components/empty-state'
import { FilterTabs } from '@/components/filter-tabs'
import { SelectButton, SelectionBar, pickOf, runBatch, saveFiles, useSelection } from '@/components/selection'
import { Loading, PageHeader, Panel, Rows, backLink, useConfirm } from '@/components/page'
import { plural } from '@/lib/groups'
import { LocalComposer, type LocalOptions } from '@/components/local-composer'

const IG = /^https:\/\/(www\.)?instagram\.com\/([\w.]+\/)?(p|reel)\/[A-Za-z0-9_-]{5,20}/
const YT = /^https:\/\/((www\.|m\.)?youtube\.com\/(shorts\/|live\/|watch\?([^#]*&)?v=)|youtu\.be\/)[A-Za-z0-9_-]{11}/
const blue = 'bg-blue-600 hover:bg-blue-700 text-white'
const NONE = '__none'
const REQ = '/carousel/requests/'
// Same as the carousel page: these can be stopped, the rest can go to the trash.
const RUNNING = ['running', 'starting', 'waiting_limit']
const red = 'border-red-200 text-red-600 hover:bg-red-50 hover:text-red-700'

interface CarouselList { local?: LocalOptions; items: CarouselItem[]; trash_count: number; dispatcher: boolean; models?: { producer: string; critic: string } }
interface Slide { n: number; png: string; mp4: string; png_download: string; mp4_download: string }
interface Carousel extends CarouselItem {
  donor_url: string; steps: { title: string; done: boolean }[]; caption: string | null; gift: string | null; report: string | null
  donor_map: string | null; messages: string[]; models?: { producer: string; critic: string }; slides_out: Slide[]; previews: string[]
  preview_video: string | null; donor: string[]; zip: string; running: boolean; warnings: string[]
  critic: null | { verdict: string; scores: { name: string; value: number }[]; best?: string; notes: string[] }
}

function NewCarousel({ models }: { models?: CarouselList['models'] }) {
  const [url, setUrl] = useState('')
  const [account, setAccount] = useState('')
  const [accounts, setAccounts] = useState<Account[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    api<Account[] | { accounts: Account[] }>('/network/accounts')
      .then(d => setAccounts((Array.isArray(d) ? d : d.accounts || []).filter(a => /^[a-z0-9][a-z0-9-]{1,31}$/.test(a.id)))).catch(() => {})
  }, [])
  const submit = async () => {
    setError('')
    const u = url.trim()
    if (!IG.test(u) && !YT.test(u)) { setError('Нужна ссылка на пост Instagram (https://www.instagram.com/p/…) или на ролик YouTube'); return }
    setBusy(true)
    try {
      const body: Record<string, unknown> = { request_key: newKey(), url: u }
      if (account) body.account = account
      const r: any = await send('/carousel/orders', body, REQ)
      if (r.ok === false) { setError(r.error || 'Заказ не запущен.'); return }
      setUrl(''); toast.success('Карусель в работе — агент начал'); location.hash = '#/carousels/' + r.slug
    } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }
  return (
    <Card className="bg-white border-gray-200 shadow-sm gap-4">
      <CardHeader>
        <CardTitle className="text-gray-900">Новая карусель</CardTitle>
        <CardDescription>Пост Instagram или ролик YouTube → наша карусель по каркасу донора, с настоящими скриншотами. Обычно 10–20 минут.</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] gap-x-6 gap-y-4 items-end">
          <label className="flex flex-col gap-2 text-sm font-medium text-gray-700">Ссылка на карусель-донора или ролик YouTube
            <div className="relative">
              <Link2 className="pointer-events-none absolute inset-y-0 start-3 my-auto size-4 text-gray-400" />
              <input value={url} onChange={e => setUrl(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') submit() }}
                placeholder="https://www.instagram.com/p/… или https://youtube.com/shorts/…"
                className="h-10 w-full rounded-md border border-input bg-white ps-9 pe-3 text-sm shadow-xs outline-none focus-visible:border-blue-500 focus-visible:ring-[3px] focus-visible:ring-blue-500/20 placeholder:text-gray-400" />
            </div>
          </label>
          {accounts.length > 0 && (
            <label className="flex flex-col gap-2 text-sm font-medium text-gray-700">Аккаунт
              <Select value={account || NONE} onValueChange={v => setAccount(v === NONE ? '' : v)}>
                <SelectTrigger className="w-full h-10 bg-white"><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE}>Без аккаунта <span className="text-muted-foreground">· как раньше</span></SelectItem>
                  {accounts.map(a => <SelectItem key={a.id} value={a.id}>{a.nick ? '@' + a.nick : a.title || a.id}</SelectItem>)}
                </SelectContent>
              </Select>
            </label>
          )}
        </div>
        <div className="mt-5 flex items-center justify-between gap-4 border-t border-gray-100 pt-4">
          <p className="text-xs text-gray-500">{error ? <span className="text-sm text-destructive">{error}</span> : models && <>Текст: {models.producer}. Лимит ChatGPT общий со «Своим B-roll».</>}</p>
          <Button onClick={submit} disabled={busy} className={blue}>{busy ? <><Loader2 className="animate-spin" />Скачиваем донора…</> : <><Plus />Сделать карусель</>}</Button>
        </div>
      </CardContent>
    </Card>
  )
}

export function CarouselsPage() {
  const [filter, setFilter] = useState<'all' | 'active' | 'done' | 'trash'>('all')
  const { data, reload } = usePoll<CarouselList>('/carousel/orders' + (filter === 'trash' ? '?trash=true' : ''), 8000)
  const { confirm, dialog } = useConfirm()
  const [working, setWorking] = useState(false)
  const all = filter === 'trash' ? [] : data?.items || []
  const active = all.filter(c => RUNNING.includes(c.state))
  const done = all.filter(c => c.state === 'completed')
  const items = useMemo(() => filter === 'trash' ? data?.items || [] : filter === 'active' ? active : filter === 'done' ? done : all, [filter, data])
  const sel = useSelection(items.map(c => c.slug))
  const show = (f: typeof filter) => { sel.clear(); setFilter(f) }
  // Same rules as the carousel page.
  const picked = items.filter(c => sel.has(c.slug))
  const toSave = picked.filter(c => !c.trashed && c.state === 'completed' && c.slides)
  const toStop = picked.filter(c => !c.trashed && RUNNING.includes(c.state))
  const toResume = picked.filter(c => !c.trashed && ['failed', 'stopped'].includes(c.state))
  const toTrash = picked.filter(c => !c.trashed && !RUNNING.includes(c.state))
  const inTrash = picked.filter(c => c.trashed)
  const batch = async (list: CarouselItem[], going: string, done: string, path: string, extra?: (r: any[]) => string, body = (_: CarouselItem) => ({})) => {
    setWorking(true)
    try { await runBatch(list, going, done, c => send(`/carousel/orders/${c.slug}/${path}`, { request_key: newKey(), ...body(c) }, REQ), extra) }
    finally { setWorking(false); sel.clear(); await reload().catch(() => {}) }
  }
  const n = (k: number) => `${k} ${plural(k, 'карусель', 'карусели', 'каруселей')}`
  const freed = (r: any[]) => { const mb = r.reduce((s, x) => s + (x.freed_mb || 0), 0); return mb ? ` · освобождено ${mb} МБ` : '' }
  const purge = (list: CarouselItem[], title: string) => confirm({
    title, danger: true, action: 'Удалить навсегда',
    text: `${plural(list.length, 'Будет удалена', 'Будут удалены', 'Будут удалены')} ${n(list.length)}: слайды, видео, донор и рабочие файлы. Останется короткая запись: текст слайдов, подпись и подарок. Восстановить будет нельзя.`,
    run: () => batch(list, 'Удаляю навсегда', 'Удалено навсегда', 'purge', freed, c => ({ confirm: c.slug })),
  })
  const askTrash = () => confirm({
    title: `Переместить в корзину ${n(toTrash.length)}?`, action: 'В корзину',
    text: ['Слайды, тексты и история сохранятся — карусели можно восстановить.',
      toStop.length ? `Идущие карусели (${toStop.length}) не трогаем — сначала их нужно остановить.` : ''].filter(Boolean).join(' '),
    run: () => batch(toTrash, 'Перемещаю в корзину', 'В корзине', 'trash'),
  })
  const counted = filter !== 'trash'
  return (
    <div className="w-full px-8 py-7 max-w-[1400px] mx-auto">
      {dialog}
      <PageHeader title="Карусели" subtitle={data?.local ? 'Подготовьте слайды и подпись для своего канала.' : 'Карусель по ссылке на источник.'} />
      {data && !data.dispatcher && <p className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">Сервис запуска каруселей сейчас недоступен — новые заказы не стартуют.</p>}
      <div className="mb-8">{data?.local ? <LocalComposer options={data.local} slides /> : data && <NewCarousel models={data.models} />}</div>
      <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
        <h2 className="text-lg font-semibold text-gray-900">Заказы</h2>
        <div className="flex flex-wrap items-center gap-3">
          {/* «Очистить всё», as own B-roll's: the usual purge of each carousel in turn (records stay in purged/). */}
          {filter === 'trash' && !!data?.items.length && (
            <Button variant="outline" disabled={working} onClick={() => purge(data.items, 'Очистить корзину?')} className={red}>
              {working ? <Loader2 className="animate-spin" /> : <Trash2 />}Очистить всё
            </Button>
          )}
          <SelectButton sel={sel} total={items.length} />
          <FilterTabs value={filter} onChange={show} tabs={[
            { id: 'all', label: 'Все', count: counted ? all.length : undefined }, { id: 'active', label: 'В работе', count: counted ? active.length : undefined },
            { id: 'done', label: 'Готовые', count: counted ? done.length : undefined }, { id: 'trash', label: 'Корзина', count: data?.trash_count }]} />
        </div>
      </div>
      {!data ? <Loading text="Загружаем карусели…" />
        : !items.length ? (filter === 'trash'
          ? <EmptyState title="Корзина пуста" description="Удалённые карусели появятся здесь." icons={[GalleryHorizontalEnd, Trash2, Inbox]} />
          : <EmptyState title="Пока нет каруселей" description="Вставьте ссылку на карусель-донора — агент сделает всё сам." icons={[GalleryHorizontalEnd, Inbox, CheckCircle2]} />)
        : <div className="grid grid-cols-1 lg:grid-cols-2 2xl:grid-cols-3 gap-4">{items.map(c => <CarouselCard key={c.slug} c={c} pick={pickOf(sel, c.slug)} />)}</div>}
      <SelectionBar sel={sel} total={items.length} noun={k => plural(k, 'карусель', 'карусели', 'каруселей')}>
        {filter === 'trash' ? <>
          <Button size="sm" variant="outline" disabled={working || !inTrash.length} onClick={() => batch(inTrash, 'Восстанавливаю', 'Восстановлено', 'restore')}><RotateCcw />Восстановить</Button>
          <Button size="sm" variant="outline" disabled={working || !inTrash.length} onClick={() => purge(inTrash, `Удалить навсегда ${n(inTrash.length)}?`)} className={red}><Trash2 />Удалить навсегда</Button>
        </> : <>
          <Button size="sm" className={blue} disabled={working || !toSave.length} title={toSave.length ? 'Архив слайдов каждой карусели' : 'Среди выбранных нет готовых'}
            onClick={() => { sel.clear(); void saveFiles(toSave.map(c => `/api/carousel/orders/${c.slug}/zip`)) }}><Download />Скачать zip{toSave.length ? ` · ${toSave.length}` : ''}</Button>
          <Button size="sm" variant="outline" disabled={working || !toStop.length} title={toStop.length ? undefined : 'Среди выбранных нет идущих'}
            onClick={() => confirm({ title: `Остановить ${n(toStop.length)}?`, text: 'Агент остановится. Продолжить можно позже с того же места.', action: 'Остановить', run: () => batch(toStop, 'Останавливаю', 'Остановлено', 'stop') })}><Pause />Остановить{toStop.length ? ` · ${toStop.length}` : ''}</Button>
          <Button size="sm" variant="outline" disabled={working || !toResume.length} title={toResume.length ? undefined : 'Среди выбранных нет остановленных'}
            onClick={() => batch(toResume, 'Запускаю', 'Продолжают работу', 'continue')}><RotateCcw />Продолжить{toResume.length ? ` · ${toResume.length}` : ''}</Button>
          <Button size="sm" variant="outline" disabled={working || !toTrash.length} onClick={askTrash}
            title={toTrash.length ? undefined : 'Идущие карусели сначала нужно остановить'}><Trash2 />В корзину{toTrash.length ? ` · ${toTrash.length}` : ''}</Button>
        </>}
      </SelectionBar>
    </div>
  )
}

function Gallery({ c }: { c: Carousel }) {
  const [i, setI] = useState(0)
  const [all, setAll] = useState(false)
  if (!c.slides_out.length) {
    if (c.previews.length) return (
      <Panel title="Черновые кадры" description="Агент ещё работает — это проверочные кадры, не финал.">
        <div className="grid grid-cols-3 gap-2">{c.previews.map(u => <img key={u} src={u} alt="" loading="lazy" className="w-full rounded-md" />)}</div>
      </Panel>
    )
    return <div className="flex aspect-[4/5] flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-gray-300 bg-white text-sm text-gray-500"><GalleryHorizontalEnd className="size-7 text-gray-300" />Слайды появятся, когда агент напишет текст и проверит раскладку.</div>
  }
  const s = c.slides_out[i]
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-3 shadow-sm">
      <div className="overflow-hidden rounded-lg bg-black">
        <video key={all ? 'all' : s.mp4} controls playsInline loop autoPlay={all} preload="metadata" poster={all ? undefined : s.png}
          src={all && c.preview_video ? c.preview_video : s.mp4} className="block w-full aspect-[4/5] object-contain" />
      </div>
      <div className="mt-3 flex gap-2 overflow-x-auto pb-1">
        {c.slides_out.map((x, k) => (
          <button key={x.n} onClick={() => { setI(k); setAll(false) }} aria-label={`Слайд ${x.n}`}
            className={`relative w-16 shrink-0 overflow-hidden rounded-md border-2 transition ${!all && k === i ? 'border-blue-500' : 'border-transparent opacity-80 hover:opacity-100'}`}>
            <img src={x.png} alt="" className="block aspect-[4/5] w-full object-cover" />
            <span className="absolute left-1 bottom-0.5 text-[11px] font-bold text-white [text-shadow:0_1px_3px_#000]">{x.n}</span>
          </button>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button asChild className={blue}><a href={c.zip} download><Download />Скачать всё (zip)</a></Button>
        <Button asChild variant="outline"><a href={s.png_download} download>PNG слайда {s.n}</a></Button>
        <Button asChild variant="outline"><a href={s.mp4_download} download>MP4 слайда {s.n}</a></Button>
        {c.preview_video && <Button variant="outline" onClick={() => setAll(true)}><Play />Вся карусель</Button>}
      </div>
    </div>
  )
}

function CopyBlock({ title, text }: { title: string; text: string }) {
  const copy = async () => { try { await navigator.clipboard.writeText(text); toast.success(`${title}: скопировано`) } catch { toast.error('Не удалось скопировать — выделите текст вручную') } }
  return (
    <Panel title={title} actions={<Button size="sm" variant="outline" onClick={copy}><Copy />Скопировать</Button>}>
      <p className="whitespace-pre-wrap text-sm text-gray-700 max-h-72 overflow-y-auto">{text}</p>
    </Panel>
  )
}

export function CarouselPage({ slug }: { slug: string }) {
  const { data: c, reload } = usePoll<Carousel>('/carousel/orders/' + encodeURIComponent(slug), 8000)
  const [busy, setBusy] = useState(false)
  const [purgeOk, setPurgeOk] = useState(false)
  const { confirm, dialog } = useConfirm()
  if (!c) return <Loading text="Загружаем карусель…" />
  const act = async (path: string, done: string | ((r: any) => string), body: object = {}, after?: () => void) => {
    setBusy(true)
    try {
      const r: any = await send(`/carousel/orders/${c.slug}/${path}`, { request_key: newKey(), ...body }, REQ)
      if (r.ok === false) toast.error(r.error || 'Не выполнено.')
      else { toast.success(typeof done === 'string' ? done : done(r)); after ? after() : await reload() }
    } catch (e: any) { toast.error(e.message) } finally { setBusy(false) }
  }
  const toList = () => { location.hash = '#/carousels' }
  const canStop = !c.trashed && RUNNING.includes(c.state)
  const canContinue = !c.trashed && ['failed', 'stopped', 'waiting_limit'].includes(c.state) && !c.running
  const canTrash = !c.trashed && !RUNNING.includes(c.state) && !c.running
  return (
    <div className="mx-auto w-full max-w-[1400px] px-8 py-7">
      {dialog}
      <PageHeader back={backLink('#/carousels', 'Все карусели')} title={<span className="text-2xl">{c.title}</span>}
        subtitle={<span className="flex flex-wrap items-center gap-2 text-sm"><StatusChip state={c.state as OrderState} />{c.progress.done} из {c.progress.total} этапов · создана {when(c.created_at)}{c.note && c.state === 'completed' ? ` · ${c.note}` : ''}</span>}
        actions={<>
          {canStop && <Button variant="outline" disabled={busy} onClick={() => confirm({ title: 'Остановить карусель?', text: 'Агент остановится. Продолжить можно позже с того же места.', action: 'Остановить', run: () => act('stop', 'Заказ остановлен') })}><Pause />Остановить</Button>}
          {canContinue && <Button className={blue} disabled={busy} onClick={() => act('continue', 'Агент продолжает работу')}><RotateCcw />Продолжить</Button>}
          {canTrash && <Button variant="outline" disabled={busy} onClick={() => confirm({ title: 'Переместить в корзину?', text: 'Карусель пропадёт из списка. Слайды, тексты и история сохранятся — её можно восстановить.', action: 'В корзину',
            run: () => act('trash', 'Карусель перемещена в корзину', {}, toList) })}><Trash2 />В корзину</Button>}
          {c.trashed && <Button className={blue} disabled={busy} onClick={() => act('restore', 'Карусель восстановлена')}><RotateCcw />Восстановить</Button>}
        </>} />
      <div className="grid grid-cols-1 xl:grid-cols-[440px_minmax(0,1fr)] gap-6 items-start">
        <Gallery c={c} />
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 items-start min-w-0">
          <div className="flex flex-col gap-6 min-w-0">
            {c.caption && <CopyBlock title="Подпись к посту" text={c.caption} />}
            {c.gift && <CopyBlock title="Подарок за слово" text={c.gift} />}
            {c.critic && (
              <Panel title="Проверка другой моделью" description={c.critic.verdict === 'ok' ? 'принято' : c.critic.verdict === 'revise' ? 'на доработку' : c.critic.verdict}>
                <div className="flex flex-wrap gap-2">{c.critic.scores.map(s => (
                  <span key={s.name} className="inline-flex items-center gap-1.5 rounded-full border border-gray-200 px-2.5 py-1 text-xs text-gray-700">
                    <b className={s.value >= 4 ? 'text-emerald-600' : s.value === 3 ? 'text-amber-600' : 'text-red-600'}>{s.value}</b>{s.name}</span>))}</div>
                {c.critic.best && <p className="mt-3 text-sm text-gray-600">Лучше всего: {c.critic.best}</p>}
              </Panel>
            )}
            {[['Отчёт агента', c.report], ['Разбор донора', c.donor_map]].filter(([, t]) => t).map(([t, text]) => (
              <details key={t} className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
                <summary className="cursor-pointer text-sm font-semibold text-gray-900">{t}</summary>
                <p className="mt-3 whitespace-pre-wrap text-sm text-gray-600">{text}</p>
              </details>
            ))}
          </div>
          <div className="flex flex-col gap-6 min-w-0">
            <Panel title="Этапы"><OrderTracking steps={c.steps} live={c.running || ['running', 'starting'].includes(c.state)} /></Panel>
            <Panel title="Донор">
              <Rows rows={[['Источник', donorLine(c)], ...(c.likes != null ? [['Реакции', `${c.likes} ♥${c.comments != null ? ` · ${c.comments} комм.` : ''}`]] as [string, string][] : []),
                ['Ссылка', <a className="text-blue-600 hover:underline" href={c.donor_url} target="_blank" rel="noopener noreferrer">открыть ↗</a>]]} />
              {c.donor.length > 0 && <div className="mt-3 grid grid-cols-4 gap-1.5">{c.donor.map(u => <a key={u} href={u} target="_blank" rel="noopener"><img src={u} alt="" loading="lazy" className="aspect-[3/4] w-full rounded object-cover" /></a>)}</div>}
            </Panel>
            {c.warnings.length > 0 && <Panel title="Предупреждения раскладки"><ul className="list-disc ps-5 text-sm text-amber-700 space-y-1">{c.warnings.map(w => <li key={w}>{w}</li>)}</ul></Panel>}
            {c.models && <Panel title="Модели"><Rows rows={[['Текст', c.models.producer], ['Проверка', c.models.critic]]} /></Panel>}
            {c.trashed && (
              <Panel title="Удалить навсегда" description="Слайды, видео, донор и рабочие файлы будут удалены с сервера. Останется короткая запись: текст слайдов, подпись и подарок.">
                <label className="flex items-start gap-2 text-sm text-gray-700"><input type="checkbox" className="mt-0.5 size-4 accent-red-600" checked={purgeOk} onChange={e => setPurgeOk(e.target.checked)} />Я понимаю, что восстановить карусель будет нельзя</label>
                <Button className="mt-3 bg-red-600 hover:bg-red-700 text-white" disabled={busy || !purgeOk}
                  onClick={() => act('purge', r => `Карусель удалена навсегда${r.freed_mb ? ` · освобождено ${r.freed_mb} МБ` : ''}`, { confirm: c.slug }, toList)}><Trash2 />Удалить навсегда</Button>
              </Panel>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
