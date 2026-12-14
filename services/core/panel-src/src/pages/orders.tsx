import { useMemo, useState } from 'react'
import { CheckCircle2, Clapperboard, Download, Gauge, Inbox, Loader2, Pause, RotateCcw, Timer, Trash2 } from 'lucide-react'
import { usePoll } from '@/lib/hooks'
import { api, newKey, send } from '@/lib/api'
import { ACTIVE } from '@/lib/format'
import { donorGroups, plural, type Group } from '@/lib/groups'
import type { Limits, Order, OrderItem, OrderList } from '@/lib/types'
import { ComposerB } from '@/components/composer-b'
import { LocalComposer } from '@/components/local-composer'
import { OrderCard } from '@/components/order-card'
import { EmptyState } from '@/components/empty-state'
import { FilterTabs, StatCard } from '@/components/filter-tabs'
import { SelectButton, SelectionBar, pickOf, runBatch, saveFiles, useSelection } from '@/components/selection'
import { Button } from '@/components/ui/button'
import { Loading, PageHeader, useConfirm } from '@/components/page'

type Filter = 'all' | 'active' | 'done' | 'trash'
// Same as the order page: these can be stopped, the rest can go to the trash.
const RUNNING = ['running', 'waiting_chat', 'waiting_limit', 'starting', 'queued']
const orders = (n: number) => `${n} ${plural(n, 'заказ', 'заказа', 'заказов')}`

export function OrdersPage({ limits }: { limits: Limits | null }) {
  const [filter, setFilter] = useState<Filter>('all')
  const { data, reload } = usePoll<OrderList>('/own-broll/orders' + (filter === 'trash' ? '?trash=true' : ''), 8000)
  const { confirm, dialog } = useConfirm()
  const [working, setWorking] = useState(false)

  const all = filter === 'trash' ? [] : data?.items || []
  // «Все» and «Готовые» fold a donor's orders into one card; running orders and the trash stay one by one
  const grouped = filter === 'all' || filter === 'done'
  const items = useMemo(() => {
    const list = data?.items || []
    if (filter === 'active') return list.filter(o => ACTIVE.includes(o.state) || o.state === 'question').map(lead => ({ lead, others: [] }))
    if (filter === 'done') return donorGroups(list.filter(o => o.state === 'completed'))
    if (filter === 'all') return donorGroups(list)
    return list.map(lead => ({ lead, others: [] as OrderItem[] }))
  }, [data, filter])
  // A folded card is picked by its donor, so a new version replacing the card keeps it picked.
  const keyOf = (g: Group) => grouped ? 'v:' + (g.lead.video_id || g.lead.slug) : g.lead.slug
  const sel = useSelection(items.map(keyOf))
  const show = (f: Filter) => { sel.clear(); setFilter(f) }

  // Picked cards → orders: a folded card acts on all versions of the donor (in «Готовые» too — or the card would come
  // back in «Все» with a failed copy), a download takes the version on the card.
  const picked = items.filter(g => sel.has(keyOf(g)))
  const donors = new Set(picked.map(keyOf))
  const members = grouped ? (data?.items || []).filter(o => donors.has('v:' + (o.video_id || o.slug))) : picked.map(g => g.lead)
  const toStop = members.filter(o => !o.trashed && RUNNING.includes(o.state))
  const toTrash = members.filter(o => !o.trashed && !RUNNING.includes(o.state))
  const toSave = picked.map(g => g.lead).filter(o => o.state === 'completed' && o.versions > 0)
  const inTrash = picked.map(g => g.lead).filter(o => o.trashed)

  const batch = async (list: OrderItem[], going: string, done: string, path: string, extra?: (r: any[]) => string, body = (_: OrderItem) => ({})) => {
    setWorking(true)
    try { await runBatch(list, going, done, o => send(`/own-broll/orders/${o.slug}/${path}`, { request_key: newKey(), ...body(o) }), extra) }
    finally { setWorking(false); sel.clear(); await reload().catch(() => {}) }
  }
  const freed = (r: any[]) => { const mb = r.reduce((s, x) => s + (x.freed_mb || 0), 0); return mb ? ` · освобождено ${mb} МБ` : '' }
  const purge = (list: OrderItem[], title: string) => confirm({
    title, danger: true, action: 'Удалить навсегда',
    text: `Будут удалены ${orders(list.length)}: видео, исходники, озвучка и рабочие файлы. Останется короткая запись: что заказано, оплачено и выдано. Восстановить будет нельзя.`,
    run: () => batch(list, 'Удаляю навсегда', 'Удалено навсегда', 'purge', freed, o => ({ confirm: o.slug })),
  })
  // The version the order page opens first (the last one, ×1.15) — the list only knows how many there are.
  const download = async () => {
    setWorking(true)
    try {
      const urls = (await runBatch(toSave, 'Готовлю ссылки', 'Скачиваю видео', async o => {
        const { versions } = await api<Order>(`/own-broll/orders/${encodeURIComponent(o.slug)}`)
        const v = versions[versions.length - 1]
        return v ? v.download_url : { ok: false, error: `нет видео: ${o.title}` }
      })) as string[]
      sel.clear()
      await saveFiles(urls)
    } finally { setWorking(false) }
  }
  const askStop = () => confirm({
    title: `Остановить ${orders(toStop.length)}?`, action: 'Остановить',
    text: 'Оплаченные голос и аватар сохранятся, заказы из очереди будут убраны из очереди. Продолжить можно позже — на странице заказа.',
    run: () => batch(toStop, 'Останавливаю', 'Остановлено', 'stop'),
  })
  const askTrash = () => confirm({
    title: `Переместить в корзину ${orders(toTrash.length)}?`, action: 'В корзину',
    text: [toTrash.some(o => !picked.some(g => g.lead === o)) ? 'Вместе с другими версиями этих роликов.' : '',
      'Файлы, видео, оплаты и история сохранятся — заказы можно восстановить.',
      toStop.length ? `Идущие заказы (${toStop.length}) не трогаем — сначала их нужно остановить.` : ''].filter(Boolean).join(' '),
    run: () => batch(toTrash, 'Перемещаю в корзину', 'В корзине', 'trash'),
  })

  const active = all.filter(o => ['running', 'starting', 'waiting_chat', 'waiting_limit', 'question'].includes(o.state)).length
  const queued = all.filter(o => o.state === 'queued').length
  const cards = useMemo(() => donorGroups(all).length, [all])
  const done = useMemo(() => donorGroups(all.filter(o => o.state === 'completed')).length, [all])
  const used = limits?.derived?.weekly_percent ?? limits?.limits?.codex?.used_percent ?? null
  const counted = filter !== 'trash'
  return (
    <div className="w-full px-8 py-7 max-w-[1400px] mx-auto">
      {dialog}
      <PageHeader title="Свой B-roll" subtitle={data?.local ? 'Соберите вертикальный ролик с озвучкой и титрами на своём компьютере.' : 'Ссылка → готовый ролик с графикой и ведущим.'} />
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
        <StatCard icon={Loader2} label="В работе" value={counted ? active : '—'} hint="агент делает сам" tint="bg-blue-50 text-blue-600" />
        <StatCard icon={Timer} label="В очереди" value={counted ? queued : '—'} hint="стартуют сами" tint="bg-amber-50 text-amber-600" />
        <StatCard icon={CheckCircle2} label="Готово" value={counted ? done : '—'} hint="всего выдано" tint="bg-emerald-50 text-emerald-600" />
        {data?.local
          ? <StatCard icon={Clapperboard} label="Сценаристы" value={data.local.writers.length} hint="подключено через API" tint="bg-violet-50 text-violet-600" />
          : <StatCard icon={Gauge} label="Лимит ChatGPT" value={used == null ? '—' : `${100 - used}%`} hint={limits?.derived?.reset_text || 'осталось на неделю'} tint="bg-violet-50 text-violet-600" />}
      </div>
      {data && !data.dispatcher && <p className="mb-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">Сервис запуска режима сейчас недоступен — новые заказы не стартуют. Уже идущие заказы продолжаются.</p>}
      <div className="mb-8">{data?.local ? <LocalComposer options={data.local} /> : data && <ComposerB />}</div>
      <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
        <h2 className="text-lg font-semibold text-gray-900">Заказы</h2>
        <div className="flex flex-wrap items-center gap-3">
        {/* Owner 2026-10-17: «Очистить всё» in the trash — the usual purge of each order in turn (records stay in purged/). */}
        {filter === 'trash' && !!data?.items.length && (
          <Button variant="outline" disabled={working} onClick={() => purge(data.items, 'Очистить корзину?')}
            className="border-red-200 text-red-600 hover:bg-red-50 hover:text-red-700">
            {working ? <Loader2 className="animate-spin" /> : <Trash2 />}Очистить всё
          </Button>
        )}
        <SelectButton sel={sel} total={items.length} />
        <FilterTabs value={filter} onChange={show} tabs={[
          { id: 'all', label: 'Все', count: counted ? cards : undefined },
          { id: 'active', label: 'В работе', count: counted ? active + queued : undefined },
          { id: 'done', label: 'Готовые', count: counted ? done : undefined },
          { id: 'trash', label: 'Корзина', count: data?.trash_count },
        ]} />
        </div>
      </div>
      {!data ? <Loading text="Загружаем заказы…" />
        : !items.length ? <EmptyState title={filter === 'trash' ? 'Корзина пуста' : 'Пока нет заказов'} description={filter === 'trash' ? 'Удалённые заказы появятся здесь.' : 'Вставьте ссылку на ролик — агент сделает всё сам.'} icons={[Clapperboard, Inbox, CheckCircle2]} />
        : <div className="grid grid-cols-1 lg:grid-cols-2 2xl:grid-cols-3 gap-4">{items.map(g => <OrderCard key={g.lead.slug} o={g.lead} more={g.others.length} pick={pickOf(sel, keyOf(g))} />)}</div>}
      <SelectionBar sel={sel} total={items.length} noun={n => plural(n, 'ролик', 'ролика', 'роликов')}>
        {filter === 'trash' ? <>
          <Button size="sm" variant="outline" disabled={working || !inTrash.length} onClick={() => batch(inTrash, 'Восстанавливаю', 'Восстановлено', 'restore')}><RotateCcw />Восстановить</Button>
          <Button size="sm" variant="outline" disabled={working || !inTrash.length} onClick={() => purge(inTrash, `Удалить навсегда ${orders(inTrash.length)}?`)}
            className="border-red-200 text-red-600 hover:bg-red-50 hover:text-red-700"><Trash2 />Удалить навсегда</Button>
        </> : <>
          <Button size="sm" className="bg-blue-600 hover:bg-blue-700 text-white" disabled={working || !toSave.length} onClick={download}
            title={toSave.length ? 'MP4 той версии, что на карточке' : 'Среди выбранных нет готовых'}><Download />Скачать{toSave.length ? ` · ${toSave.length}` : ''}</Button>
          <Button size="sm" variant="outline" disabled={working || !toStop.length} onClick={askStop}
            title={toStop.length ? undefined : 'Среди выбранных нет идущих'}><Pause />Остановить{toStop.length ? ` · ${toStop.length}` : ''}</Button>
          <Button size="sm" variant="outline" disabled={working || !toTrash.length} onClick={askTrash}
            title={toTrash.length ? undefined : 'Идущие заказы сначала нужно остановить'}><Trash2 />В корзину{toTrash.length ? ` · ${toTrash.length}` : ''}</Button>
        </>}
      </SelectionBar>
    </div>
  )
}
