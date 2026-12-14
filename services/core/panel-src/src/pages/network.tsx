import { toast } from 'sonner'
import { useState } from 'react'
import { AlertTriangle, Bot, CalendarClock, CircleCheck, Info, Power, Share2, Users, XCircle } from 'lucide-react'
import { usePoll } from '@/lib/hooks'
import { api } from '@/lib/api'
import type { Limits } from '@/lib/types'
import { Button } from '@/components/ui/button'
import { Loading, PageHeader, Panel, Rows, useConfirm } from '@/components/page'
import { RateLimitMeter } from '@/components/rate-limit-meter'
import { EmptyState } from '@/components/empty-state'
import { StatCard } from '@/components/filter-tabs'

interface Publication { platform: string; state: string; permalink?: string; error?: string }
interface Release {
  slot_at?: string; slot_at_msk?: string; kind: string; state: string; account?: string; account_id?: string; topic?: string
  error?: string; reason?: string; donor_url?: string; donor?: { url?: string } | string; donor_id?: string; publications?: Publication[]
}
interface ChannelProfile { enabled?: boolean; username?: string; handle?: string; display_name?: string; url?: string }
interface NetAccount { id: string; nick?: string; title?: string; status: string; platforms?: Record<string, any>; platform_profiles?: Record<string, ChannelProfile>; schedule?: { carousel?: string; video?: string } }
interface Overview {
  local?: boolean
  accounts: NetAccount[]; counts?: { published?: number; not_published?: number; failed?: number; pending?: number }
  releases?: { today?: Release[]; yesterday?: Release[] }; events?: { at: string; level: string; message: string; account?: string | null }[]
  system?: { running: boolean; changed_at?: string; video_engine?: string }
}

const msk = (v?: string, day = false) => {
  const d = v ? new Date(v) : null
  return d && Number.isFinite(d.getTime()) ? d.toLocaleString('ru-RU', { timeZone: 'Europe/Moscow', ...(day ? { day: 'numeric', month: 'short' } : {}), hour: '2-digit', minute: '2-digit' }) : '—'
}
const LABELS: Record<string, string> = { planned: 'Запланирован', starting: 'Делается', producing: 'Делается', produced: 'Готов · подготовка', preparing: 'Готов · подготовка', ready: 'Готов', publishing: 'Выкладывается', published: 'Выложен', failed: 'Не выложен', publish_failed: 'Не выложен', skipped: 'Не выложен', held: 'Ждёт доступа к площадке' }
const tone = (s: string) => s === 'published' ? 'bg-green-100 text-green-700' : ['failed', 'publish_failed', 'skipped'].includes(s) ? 'bg-red-100 text-red-700' : s === 'held' ? 'bg-yellow-100 text-yellow-800' : 'bg-blue-100 text-blue-700'
const safe = (v?: string) => { try { const u = new URL(v || ''); return ['http:', 'https:'].includes(u.protocol) ? u.href : '' } catch { return '' } }

function connected(p: any) {
  const on = typeof p === 'boolean' ? p : p?.connected ?? p?.enabled ?? false
  return on && p?.ok !== false && p?.access?.ok !== false
}

function SystemSwitch({ system, reload }: { system: NonNullable<Overview['system']>; reload: () => void }) {
  const { confirm, dialog } = useConfirm()
  const on = system.running
  const toggle = () => confirm({
    title: on ? 'Остановить сеть?' : 'Запустить сеть?',
    text: on ? 'Новые заказы и выкладка остановятся, текущие заказы доделаются.' : 'Сеть продолжит подбирать доноров, делать и выкладывать выпуски по расписанию.',
    action: on ? 'Остановить' : 'Запустить', danger: on,
    run: async () => { try { await api('/network/system', { method: 'POST', body: JSON.stringify({ running: !on }) }); toast.success(on ? 'Система остановлена' : 'Система запущена'); reload() } catch (e: any) { toast.error(e.message || 'Не удалось переключить') } },
  })
  return (
    <section className={`mb-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border p-5 shadow-sm ${on ? 'border-emerald-200 bg-emerald-50/50' : 'border-red-200 bg-red-50/50'}`}>
      {dialog}
      <div className="flex items-start gap-4 min-w-0">
        <span className={`mt-1 grid size-10 shrink-0 place-items-center rounded-full ${on ? 'bg-emerald-100 text-emerald-700' : 'bg-red-100 text-red-600'}`}><Power className="size-5" /></span>
        <div>
          <h2 className={`text-lg font-semibold ${on ? 'text-emerald-800' : 'text-red-700'}`}>{on ? 'Система запущена' : 'Система остановлена'}</h2>
          <p className="text-sm text-gray-600 max-w-3xl">{on ? 'Сеть сама подбирает доноров, делает карусели и ролики и выкладывает их по расписанию.' : 'Новые заказы, выкладка, подбор доноров и автоответ стоят. Заказы, которые уже идут, доделаются. Бот, лимиты и статистика работают.'}
            {system.changed_at && <span className="text-gray-400"> · с {msk(system.changed_at, true)} МСК</span>}</p>
        </div>
      </div>
      <Button onClick={toggle} className={on ? 'bg-white border border-gray-300 text-gray-800 hover:bg-gray-50' : 'bg-blue-600 hover:bg-blue-700 text-white'}>{on ? 'Остановить' : 'Запустить'}</Button>
    </section>
  )
}

// Owner 2026-11-20 «а где эта заветная кнопка?» → «Да, добавь»: the video autopilot (autolaunch) on/off.
// The network switch above only publishes and plans; the plan's videos are started by the autopilot.
interface Autopilot {
  enabled: boolean; pending: boolean; stuck: boolean; wanted?: boolean | null; switched_at?: string; ok?: boolean | null; output?: string | null
  window_left_min?: number; week_left_min?: number
  last?: { at?: string; free?: string[]; refused?: Record<string, string>; queue?: string[]; due?: number; next?: string[]; started?: number; block?: string | null } | null
}

function AutopilotSwitch() {
  const { data, reload } = usePoll<Autopilot>('/network/autopilot', 10000)
  const { confirm, dialog } = useConfirm()
  if (!data) return null
  const on = data.enabled
  const rules = `окно ≥${data.window_left_min ?? 90} %, неделя ≥${data.week_left_min ?? 9} %`
  const last = data.last
  const free = last?.free?.length ?? 0, total = free + Object.keys(last?.refused || {}).length
  const toggle = () => confirm({
    title: on ? 'Выключить автопилот роликов?' : 'Включить автопилот роликов?',
    text: on ? 'Новые ролики из контент-плана перестанут запускаться. Заказы, которые уже идут, доделаются.'
      : `Сразу и потом каждые 10 минут каждый свободный аккаунт Claude (${rules}) возьмёт следующий ролик контент-плана по времени выхода. Если аккаунты свободны, ролики уйдут в работу сразу.`,
    action: on ? 'Выключить' : 'Включить', danger: on,
    run: async () => {
      try { await api('/network/autopilot', { method: 'POST', body: JSON.stringify({ enabled: !on }) }); toast.success(on ? 'Выключаем автопилот…' : 'Включаем автопилот…'); reload() }
      catch (e: any) { toast.error(e.message || 'Не удалось переключить') }
    },
  })
  return (
    <section className={`mb-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border p-5 shadow-sm ${on ? 'border-emerald-200 bg-emerald-50/50' : 'border-gray-200 bg-white'}`}>
      {dialog}
      <div className="flex items-start gap-4 min-w-0">
        <span className={`mt-1 grid size-10 shrink-0 place-items-center rounded-full ${on ? 'bg-emerald-100 text-emerald-700' : 'bg-gray-100 text-gray-500'}`}><Bot className="size-5" /></span>
        <div>
          <h2 className={`text-lg font-semibold ${on ? 'text-emerald-800' : 'text-gray-900'}`}>{on ? 'Автопилот роликов включён' : 'Автопилот роликов выключен'}</h2>
          <p className="text-sm text-gray-600 max-w-3xl">
            {on ? `Каждые 10 минут свободные аккаунты Claude (${rules}) берут следующие ролики контент-плана по времени выхода — по ролику на аккаунт.`
              : 'Ролики из контент-плана сами в работу не уходят. Сеть выше только выкладывает готовое.'}
            {data.switched_at && <span className="text-gray-400"> · с {msk(data.switched_at, true)} МСК</span>}</p>
          {on && last?.at && <p className="mt-1 text-sm text-gray-500">
            Последний осмотр {msk(last.at)}: {last.block ? last.block : `свободно ${free} из ${total}, запущено ${last.started ?? 0}, в плане ${last.due ?? '—'}`}</p>}
          {data.pending && <p className="mt-1 text-sm text-blue-700">{data.wanted ? 'Включаем — первый осмотр может занять пару минут…' : 'Выключаем…'}</p>}
          {data.stuck && <p className="mt-1 text-sm text-amber-700">Просьба висит больше 10 минут без ответа — проверьте службу autolaunch-switch.</p>}
          {!data.pending && data.ok === false && <p className="mt-1 text-sm text-red-700">Переключить не удалось: {data.output || 'ошибка без текста'}</p>}
        </div>
      </div>
      <Button onClick={toggle} disabled={data.pending} className={on ? 'bg-white border border-gray-300 text-gray-800 hover:bg-gray-50' : 'bg-blue-600 hover:bg-blue-700 text-white'}>
        {data.pending ? (data.wanted ? 'Включаем…' : 'Выключаем…') : on ? 'Выключить' : 'Включить'}</Button>
    </section>
  )
}

// Owner 2026-11-01: режим роликов контент-плана. Запущенные заказы не меняются.
const VIDEO_MODES = [
  { id: 'gpt', name: 'GPT', hint: 'режиссёр и сборщики GPT' },
  { id: 'skill-claude', name: 'GPT + Claude', hint: 'сценарий GPT, графика Claude по скилу' },
  // 2026-11-14: графика студии @demo_creator_6 (tools/studio_graphics.py), качество «витрины» v10
  { id: 'studio-claude', name: 'Студия', hint: 'сценарий GPT, мультик студии на Claude' },
]

function VideoMode({ system, reload }: { system: NonNullable<Overview['system']>; reload: () => void }) {
  const value = system.video_engine || 'gpt'
  const choose = async (id: string) => {
    if (id === value) return
    try {
      await api('/network/video-engine', { method: 'POST', body: JSON.stringify({ engine: id }) })
      toast.success('Режим видео изменён')
      reload()
    } catch { toast.error('Не удалось изменить режим') }
  }
  return (
    <section className="mb-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className="min-w-0">
        <h2 className="text-lg font-semibold text-gray-900">Режим видео</h2>
        <p className="text-sm text-gray-600 max-w-3xl">Для новых роликов из контент-плана, запущенные заказы не меняются.
          {value === 'skill-claude' && ' Один ролик тратит примерно 25–30 % пятичасового окна Claude.'}
          {value === 'studio-claude' && ' Один ролик — 1–3 часа работы Claude (Opus): несколько пятичасовых окон и примерно 15–30 % недели аккаунта Pro.'}</p>
      </div>
      <div role="radiogroup" aria-label="Режим видео" className="grid grid-cols-3 gap-1 rounded-md border border-gray-200 bg-white p-1">
        {VIDEO_MODES.map(m => (
          <button key={m.id} type="button" role="radio" aria-checked={value === m.id} onClick={() => choose(m.id)}
            className={`flex flex-col items-center rounded px-4 py-1.5 leading-tight transition ${value === m.id ? 'bg-blue-600 text-white shadow-sm' : 'text-gray-700 hover:bg-gray-100'}`}>
            <span className="text-sm font-semibold">{m.name}</span>
            <span className={`text-[11px] font-normal ${value === m.id ? 'text-blue-100' : 'text-gray-500'}`}>{m.hint}</span>
          </button>
        ))}
      </div>
    </section>
  )
}

function ReleaseRow({ r, accounts }: { r: Release; accounts: NetAccount[] }) {
  const acc = accounts.find(a => a.id === (r.account || r.account_id))
  const name = acc?.nick ? '@' + acc.nick : acc?.title || r.account || r.account_id || 'Без аккаунта'
  const donor = safe(r.donor_url || (typeof r.donor === 'object' ? r.donor?.url : undefined))
  const reason = r.error || r.reason
  return (
    <li className="grid grid-cols-[56px_minmax(0,1fr)] gap-3 border-t border-gray-100 py-3 first:border-0 first:pt-0">
      <time className="text-sm tabular-nums text-gray-500">{msk(r.slot_at || r.slot_at_msk)}</time>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <strong className="text-sm text-gray-900">{r.kind === 'carousel' ? 'Карусель' : 'Ролик'}</strong>
          <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${tone(r.state)}`}>{LABELS[r.state] || 'Состояние неизвестно'}</span>
        </div>
        <p className="text-xs text-gray-500">{name}{r.topic ? ' · ' + r.topic : ''}</p>
        {reason && <p className="mt-1 text-xs text-red-600 whitespace-pre-wrap">{reason}</p>}
        <div className="mt-1 flex flex-wrap gap-3 text-xs">
          {donor && <a className="text-blue-600 hover:underline" href={donor} target="_blank" rel="noopener noreferrer">Донор ↗</a>}
          {(r.publications || []).map((p, i) => {
            const href = safe(p.permalink), label = p.platform === 'instagram' ? 'Instagram' : p.platform === 'youtube' ? 'YouTube' : p.platform
            const st = ({ pending: 'запланирована', publishing: 'выкладывается', published: 'выложена', failed: 'не выложена', skipped: 'пропущена' } as any)[p.state] || '?'
            return <span key={i} className="text-gray-600">{href ? <a className="text-blue-600 hover:underline" href={href} target="_blank" rel="noopener noreferrer">{label} ↗</a> : label} · {st}{p.error ? ' — ' + p.error : ''}</span>
          })}
        </div>
      </div>
    </li>
  )
}

function Day({ title, items, accounts }: { title: string; items: Release[]; accounts: NetAccount[] }) {
  const sorted = [...items].sort((a, b) => String(a.slot_at || a.slot_at_msk || '').localeCompare(String(b.slot_at || b.slot_at_msk || '')))
  return (
    <Panel title={title}>
      {sorted.length ? <ol>{sorted.map((r, i) => <ReleaseRow key={i} r={r} accounts={accounts} />)}</ol> : <p className="text-sm text-gray-400">Выпусков нет.</p>}
    </Panel>
  )
}

function LocalAccounts({ reload }: { reload: () => void }) {
  const [busy, setBusy] = useState(false)
  const [id, setId] = useState('')
  const [nick, setNick] = useState('')
  const [title, setTitle] = useState('')
  const add = async () => {
    setBusy(true)
    try {
      await api('/network/accounts', {method: 'POST', body: JSON.stringify({id, nick, title})})
      setId(''); setTitle(''); setNick(''); reload()
      toast.success('Карточка создана. Теперь можно привязать канал.')
    } catch (e: any) { toast.error(e.message) } finally { setBusy(false) }
  }
  const cls = 'block mt-1.5 w-full p-2.5 rounded-lg border border-gray-200 text-sm'
  return <section className="mb-6 rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
    <h2 className="font-semibold">Добавить канал</h2>
    <p className="mt-1 text-sm text-gray-600">Создайте карточку для своих роликов. Вход в YouTube и Instagram выполняется отдельно через OAuth.</p>
    <div className="mt-4 grid items-end gap-3 text-sm lg:grid-cols-[1fr_1fr_1fr_auto]">
      <label>ID для команд<input className={cls} placeholder="studio" value={id} onChange={e=>setId(e.target.value)} maxLength={32}/></label>
      <label>Название<input className={cls} placeholder="Моя студия" value={title} onChange={e=>setTitle(e.target.value)} maxLength={100}/></label>
      <label>Ник<input className={cls} placeholder="@my_channel" value={nick} onChange={e=>setNick(e.target.value)} maxLength={100}/></label>
      <Button disabled={busy || !id || !title.trim() || !nick.trim()} onClick={add}>Создать карточку</Button>
    </div>
    <p className="mt-4 text-sm text-gray-500">Автопубликация выключена. <a className="text-blue-600 hover:underline" target="_blank" rel="noreferrer" href="https://github.com/vadimlitvimov-spec/ai-video-factory/blob/main/docs/CHANNELS.md">Как подключить каналы и выложить ролик</a></p>
  </section>
}

export function NetworkPage({ limits }: { limits: Limits | null }) {
  const { data, error, reload } = usePoll<Overview>('/network/overview', 30000)
  if (!data) return error ? <div className="p-8"><Panel title="Сеть аккаунтов"><p className="text-sm text-gray-500">Данные сети недоступны: {error}. Повторим через 30 секунд.</p></Panel></div> : <Loading text="Загружаем сеть…" />
  const accounts = data.accounts || []
  const channels = accounts.flatMap(account => (['instagram', 'youtube'] as const)
    .filter(platform => connected(account.platforms?.[platform]) || account.platform_profiles?.[platform]?.username || account.platform_profiles?.[platform]?.handle)
    .map(platform => ({ account, platform, profile: account.platform_profiles?.[platform] })))
  const c = data.counts || {}
  const codex = limits?.limits?.codex, p = limits?.providers || {}
  const num = (v?: number) => typeof v === 'number' ? v.toLocaleString('ru-RU') : '—'
  const events = (data.events || []).slice(0, 20)
  return (
    <div className="w-full px-8 py-7 max-w-[1400px] mx-auto">
      <PageHeader title="Сеть аккаунтов" subtitle={data.local ? 'Свои каналы и доступы к публикации' : 'Карусели и ролики по расписанию, время московское · обновление каждые 30 секунд'} />
      {data.local ? <LocalAccounts reload={reload} /> : <>
        {data.system && <SystemSwitch system={data.system} reload={reload} />}
        <AutopilotSwitch />
        {data.system && <VideoMode system={data.system} reload={reload} />}
      </>}
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
        <StatCard icon={CircleCheck} label="Вышло за 7 дней" value={num(c.published)} tint="bg-emerald-50 text-emerald-600" />
        <StatCard icon={XCircle} label="Не вышло" value={num(c.not_published ?? c.failed)} tint="bg-red-50 text-red-600" />
        <StatCard icon={CalendarClock} label="В работе" value={num(c.pending)} tint="bg-blue-50 text-blue-600" />
        <StatCard icon={Users} label="Каналов" value={channels.length} tint="bg-violet-50 text-violet-600" />
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 mb-6">
        <RateLimitMeter label="Недельный лимит ChatGPT" usedPercent={limits?.derived?.weekly_percent ?? codex?.used_percent ?? null} resetAt={codex?.resets_at} windowMinutes={codex?.window_minutes} className="border-gray-200 bg-white shadow-sm" />
        <Panel title="Сервисы" className="lg:col-span-2">
          <Rows rows={[
            ['HeyGen', p.heygen?.ok === false ? 'нет данных' : `${num(p.heygen?.remaining)} кредитов`],
            ['ElevenLabs', p.elevenlabs?.ok === false ? 'нет данных' : `${num(p.elevenlabs?.remaining)} символов`],
            ['Воркер озвучки', p.voice_worker?.ok ? 'жив' : p.voice_worker?.ok === false ? `молчит ${Math.floor(p.voice_worker.age_minutes || 0)} мин` : 'нет данных', p.voice_worker?.ok === false ? 'text-red-600' : p.voice_worker?.ok ? 'text-emerald-600' : ''],
          ]} />
        </Panel>
      </div>
      <h2 className="text-lg font-semibold text-gray-900 mb-4">Каналы</h2>
      {channels.length ? (
        <div className="grid grid-cols-1 md:grid-cols-2 2xl:grid-cols-3 gap-4 mb-6">
          {channels.map(({ account: a, platform, profile }) => {
            const name = platform === 'youtube' ? 'YouTube' : 'Instagram'
            const identity = profile?.handle || profile?.username
            const title = identity ? '@' + identity.replace(/^@/, '') : profile?.display_name || name
            const link = safe(profile?.url)
            const isConnected = connected(a.platforms?.[platform])
            return <Panel key={`${a.id}:${platform}`} title={title} description={`${name}${profile?.display_name ? ` · ${profile.display_name}` : ''}`}
              actions={<span className="rounded-md bg-gray-100 px-2 py-0.5 text-[11px] font-medium text-gray-600">{({ pilot: 'Пилот', live: 'Боевой', paused: 'На паузе' } as any)[a.status] || 'Статус неизвестен'}</span>}>
              <Rows rows={[
                ['Подключение', isConnected ? 'подключён' : 'нет доступа', isConnected ? 'text-emerald-600' : 'text-amber-600'],
                ['Группа', a.title || a.id],
                ['Расписание', platform === 'youtube' ? `ролик ${a.schedule?.video || '18:00'} МСК` : `карусель ${a.schedule?.carousel || '12:00'} · ролик ${a.schedule?.video || '18:00'} МСК`],
              ]} />
              <div className="mt-3 flex flex-wrap gap-4 text-sm">
                <a href={`#/stats/${a.id}/${platform}`} className="font-medium text-blue-600 hover:underline">Статистика {name}</a>
                {link && <a href={link} target="_blank" rel="noreferrer" className="text-gray-500 hover:underline">Открыть канал ↗</a>}
              </div>
            </Panel>
          })}
        </div>
      ) : <div className="mb-6"><EmptyState title="Каналов пока нет" description="Карточки появятся после подключения Instagram или YouTube." icons={[Users, Share2, CalendarClock]} /></div>}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
        <Day title="Сегодня" items={data.releases?.today || []} accounts={accounts} />
        <Day title="Вчера" items={data.releases?.yesterday || []} accounts={accounts} />
      </div>
      <Panel title="Последние события">
        {events.length ? (
          <ol className="relative ms-2 border-s border-gray-200">
            {events.map((e, i) => (
              <li key={i} className="ms-5 pb-4 last:pb-0">
                <span className={`absolute -start-[9px] mt-0.5 grid size-[18px] place-items-center rounded-full bg-white ring-2 ${e.level === 'error' ? 'ring-red-200 text-red-600' : e.level === 'warn' ? 'ring-amber-200 text-amber-600' : 'ring-gray-200 text-gray-400'}`}>
                  {e.level === 'error' ? <XCircle className="size-3" /> : e.level === 'warn' ? <AlertTriangle className="size-3" /> : <Info className="size-3" />}
                </span>
                <time className="text-xs text-gray-400">{msk(e.at, true)} МСК{e.account ? ` · ${e.account}` : ''}</time>
                <p className="text-sm text-gray-800 whitespace-pre-wrap">{e.message}</p>
              </li>
            ))}
          </ol>
        ) : <p className="text-sm text-gray-400">Событий пока нет.</p>}
      </Panel>
    </div>
  )
}
