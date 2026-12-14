import { useEffect, useState } from 'react'
import { Toaster, toast } from 'sonner'
import { Gauge } from 'lucide-react'
import { useHashRoute, usePoll } from '@/lib/hooks'
import { api } from '@/lib/api'
import type { Limits, OrderList } from '@/lib/types'
import { SidebarB } from '@/components/sidebar-b'
import { OrdersPage } from '@/pages/orders'
import { OrderPage } from '@/pages/order'
import { CarouselPage, CarouselsPage } from '@/pages/carousels'
import { NetworkPage } from '@/pages/network'
import { DonorsPage } from '@/pages/donors'
import { PlanPage } from '@/pages/plan'
import { ChannelPage } from '@/pages/channel'
import { StatsPage } from '@/pages/stats'
import { CostsPage } from '@/pages/system'
import { ImagesPage } from '@/pages/images'

const TITLES: Record<string, string> = { 'own-broll': 'Свой B-roll', carousels: 'Карусели', plan: 'Контент-план', channel: 'Канал', network: 'Сеть аккаунтов', donors: 'База доноров', stats: 'Статистика', costs: 'Лимиты и расходы', images: 'Генерация изображений' }
// Old Factory routes (and links to them from bots and notes) open in the classic panel.
const LEGACY = ['queue', 'library', 'media', 'settings', 'jobs']

// A write whose answer was lost (closed tab, dropped tunnel) is resent with the same request key.
function PendingBanner() {
  const [item, setItem] = useState<{ path: string; body: Record<string, unknown> } | null>(() => { try { return JSON.parse(localStorage.getItem('ceh.pending') || 'null') } catch { return null } })
  const [busy, setBusy] = useState(false)
  if (!item) return null
  const retry = async () => {
    setBusy(true)
    try {
      const r: any = await api(item.path, { method: 'POST', body: JSON.stringify(item.body) })
      localStorage.removeItem('ceh.pending'); setItem(null); toast.success('Ответ восстановлен')
      if (r.slug) location.hash = (item.path.startsWith('/carousel') ? '#/carousels/' : '#/own-broll/') + r.slug
    } catch (e: any) { toast.error(e.message) } finally { setBusy(false) }
  }
  return (
    <div className="mx-8 mt-4 flex items-center justify-between gap-4 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
      <span>Последнее действие отправлено, но ответ сервера не дошёл. Повторите — заявка с тем же ключом не задвоится.</span>
      <button onClick={retry} disabled={busy} className="shrink-0 rounded-md bg-white px-3 py-1.5 font-medium border border-amber-300 hover:bg-amber-100 disabled:opacity-50">Повторить</button>
    </div>
  )
}

export default function App() {
  const route = useHashRoute()
  const [online, setOnline] = useState(true)
  const [authed, setAuthed] = useState<boolean | null>(null)
  const limits = usePoll<Limits>(authed ? '/network/limits' : null, 30000)
  const list = usePoll<OrderList>(authed ? '/own-broll/orders' : null, 15000)
  const carousels = usePoll<{ items: { state: string }[] }>(authed ? '/carousel/orders' : null, 15000)
  const running = {
    video: (list.data?.items || []).filter(o => ['running', 'starting', 'waiting_chat', 'waiting_limit'].includes(o.state)).length,
    carousel: (carousels.data?.items || []).filter(o => ['running', 'starting', 'waiting_limit'].includes(o.state)).length,
  }

  useEffect(() => {
    document.documentElement.classList.remove('dark')
    void (async () => {
      // Entry link from the desktop shortcut: /#ticket=<t>&next=#/own-broll (same exchange as the classic panel).
      if (location.hash.startsWith('#ticket=')) {
        const params = new URLSearchParams(location.hash.slice(1))
        const next = params.get('next') || ''
        history.replaceState(null, '', location.pathname + (/^#\/[A-Za-z0-9/_-]{1,120}$/.test(next) ? next : '#/own-broll'))
        window.dispatchEvent(new HashChangeEvent('hashchange'))
        try { await api('/login', { method: 'POST', body: JSON.stringify({ ticket: params.get('ticket') }) }) }
        catch (e: any) { if (e.status !== 401) { setAuthed(false); setOnline(e.status !== 0); return } }  // a used link must not lock out a live session
      }
      try { await api('/session'); setAuthed(true) } catch (e: any) { setAuthed(false); setOnline(e.status !== 0) }
    })()
  }, [])
  useEffect(() => { setOnline(!list.error) }, [list.error])

  const [section, slug, platform] = route.split('/')
  useEffect(() => {
    if (!authed) return
    if (LEGACY.includes(section)) { location.href = '/classic' + location.hash; return }
    if (!TITLES[section]) location.hash = '#/own-broll'
    document.title = `${TITLES[section] || 'Цех'} — Цех`
    window.scrollTo(0, 0)
  }, [section, slug, authed])

  if (authed === null) return <div className="min-h-screen bg-gray-50" />
  if (authed === false) return (
    <div className="flex min-h-screen items-center justify-center bg-gray-50 p-8 text-center">
      <div><h1 className="text-xl font-semibold text-gray-900">{online ? 'Нужен вход' : 'Нет связи с сервером'}</h1>
        <p className="mt-2 text-sm text-gray-500">{online ? 'Получите новую ссылку командой docker compose exec studio vf-login или ./scripts/login-link.sh.' : 'Убедитесь, что цех запущен. Затем получите новую ссылку входа.'}</p></div>
    </div>
  )

  const page = section === 'carousels' ? (slug ? <CarouselPage key={slug} slug={slug} /> : <CarouselsPage />)
    : section === 'network' ? <NetworkPage limits={limits.data} />
    : section === 'plan' ? <PlanPage />
    : section === 'channel' ? <ChannelPage />
    : section === 'donors' ? <DonorsPage />
    : section === 'stats' ? <StatsPage account={slug} platform={platform} />
    : section === 'costs' ? <CostsPage limits={limits.data} />
    : section === 'images' ? <ImagesPage />
    : slug ? <OrderPage key={slug} slug={slug} /> : <OrdersPage limits={limits.data} />
  const used = limits.data?.derived?.weekly_percent ?? null

  return (
    <div className="flex min-h-screen w-full bg-gray-50 text-gray-900">
      <SidebarB active={section} running={running} online={online} />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-end gap-2 px-8 pt-4">
          {list.data?.local ? <span className="text-sm text-gray-500">Локальная сборка</span> : <a href="#/costs" title={limits.data?.derived?.reset_text} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 text-sm text-gray-600 hover:text-gray-900">
            <Gauge className="size-4" />ChatGPT <span className={`font-medium tabular-nums ${used != null && used >= 85 ? 'text-red-600' : used != null && used >= 70 ? 'text-amber-600' : 'text-gray-900'}`}>{used == null ? '—' : `${100 - used}%`}</span>
          </a>}
          <div className="size-9 rounded-lg bg-white border border-gray-200 grid place-items-center text-xs font-semibold text-gray-700">ОП</div>
        </header>
        <PendingBanner />
        <main className="flex-1">{page}</main>
      </div>
      <Toaster position="bottom-right" richColors />
    </div>
  )
}
