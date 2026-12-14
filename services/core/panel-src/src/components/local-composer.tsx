import { useRef, useState } from 'react'
import { ArrowRight, Loader2, FileText } from 'lucide-react'
import { api, newKey, send } from '@/lib/api'
import { usePoll } from '@/lib/hooks'
import type { Account } from '@/lib/types'
import { Button } from '@/components/ui/button'

export type LocalOptions = { writers: string[]; elevenlabs: boolean; default_voice: string; studios: string[]; transcription: boolean }
type Schedule = { enabled: boolean; entries: { id: string; at: string; title: string; kind: 'video'|'carousel'; account?: string; state: 'pending'|'submitted'|'failed'; slug?: string; paid: boolean; error?: string }[] }
const schedulePath = '/production/schedule'
const field = 'mt-1.5 block w-full rounded-lg border border-gray-200 bg-white p-2.5 text-sm font-normal shadow-xs outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100'
const sample = 'Как получается короткое видео? Сначала пишем текст. Голос читает его по фразам. К каждой фразе добавляем титры и движение. Остаётся собрать всё в один ролик. Вот и результат!'

export function LocalComposer({ options, slides = false }: { options: LocalOptions; slides?: boolean }) {
  const [text, setText] = useState('')
  const [url, setUrl] = useState('')
  const [title, setTitle] = useState('')
  const [writer, setWriter] = useState('manual')
  const [production, setProduction] = useState(true)
  const [studio, setStudio] = useState(options.studios?.includes('kinetic') ? 'kinetic' : 'local')
  const [speech, setSpeech] = useState(false)
  const [language, setLanguage] = useState('auto')
  const [later, setLater] = useState(false)
  const [at, setAt] = useState('')
  const [notice, setNotice] = useState('')
  const pending = useRef({ key: '', value: '' })
  const schedule = usePoll<Schedule>(schedulePath, 15000)
  const transcribe = production && speech && !!url.trim() && !url.includes('instagram.com') && (writer !== 'manual' || !text.trim())
  const [account, setAccount] = useState('')
  const [paidVoice, setPaidVoice] = useState(false)
  const [voice, setVoice] = useState(options.default_voice)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const {data: accounts} = usePoll<Account[]>('/network/accounts', 30000)
  const paid = writer !== 'manual' || paidVoice
  const canSend = (text.trim() || url.trim()) && (!paidVoice || voice.trim()) && (!later || !!at)
  const changeSchedule = async (id?: string) => {
    if (busy || !schedule.data) return
    const enabled = !schedule.data.enabled
    if (id ? !window.confirm('Убрать отложенное задание?') : enabled && !window.confirm('Включить сборку по расписанию? Просроченные задания начнут собираться сразу. Заказы с платными сервисами используют ваш баланс.')) return
    setBusy(true); setError(''); setNotice('')
    try {
      if (id) await api(schedulePath + '/' + id, { method: 'DELETE' })
      else await api(schedulePath + '/switch', { method: 'POST', body: JSON.stringify({ enabled }) })
      await schedule.reload()
    } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }
  const submit = async () => {
    if (busy || !canSend) return
    if (later && !(new Date(at).getTime() > Date.now())) { setError('Выберите будущее время.'); return }
    if (paid && !window.confirm((later ? 'Разрешить при запуске по расписанию' : 'Разрешить сейчас') + ' отправку материала выбранным сервисам? ' + (production && writer !== 'manual' ? 'Три запроса к языковой модели. ' : '') + 'Возможны списания по вашим тарифам.')) return
    setBusy(true)
    setError(''); setNotice('')
    try {
      const prefix = slides ? '/carousel' : '/own-broll'
      const request = { title: title.trim(), text: text.trim(), url: url.trim(), writer, production, transcribe, language,
        ...(account ? { account } : {}), ...(!slides ? { engine: 'local', studio: production ? studio : 'local' } : {}), ...(paidVoice ? {voice_id: voice.trim()} : {}) }
      const value = JSON.stringify([at, later, request])
      if (pending.current.value !== value) pending.current = { value, key: newKey() }
      if (later) {
        await api(schedulePath, { method: 'POST', body: JSON.stringify({ at: new Date(at).toISOString(),
          kind: slides ? 'carousel' : 'video', request, client_id: pending.current.key, confirm_paid: paid }) })
        setNotice('Задание добавлено в расписание.'); setAt(''); setLater(false)
        await schedule.reload()
        return
      }
      const result = await send(prefix + '/orders', { request_key: pending.current.key, ...request }, prefix + '/requests/')
      if (!result.ok || !result.slug) throw new Error(result.error || 'Не удалось создать заказ.')
      location.hash = (slides ? '#/carousels/' : '#/own-broll/') + result.slug
    } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }
  return <section className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
    <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
      <h2 className="font-semibold">{slides ? 'Новая карусель' : 'Новый ролик'}</h2>
      <Button variant="outline" size="sm" onClick={() => {
        if ((text || title || url) && !window.confirm('Заменить введённый текст примером?')) return
        setText(sample); setTitle('От текста до видео'); setUrl(''); setWriter('manual'); setPaidVoice(false); setError(''); setLater(false); setSpeech(false); setNotice('')
      }}><FileText />Вставить пример</Button>
    </div>
    <div className="grid gap-5 lg:grid-cols-[1.65fr_1fr] text-sm font-medium text-gray-800">
      <div className="flex flex-col gap-3">
        <label>Заголовок<input className={field} maxLength={100} value={title} onChange={e => setTitle(e.target.value)} placeholder="Можно оставить пустым" /></label>
        <label>{writer === 'manual' ? 'Готовый текст' : 'Тема и факты для сценариста'}<span className="float-right text-xs text-gray-400">{text.length} / 1200</span>
          <textarea className={field} rows={5} value={text} onChange={e => setText(e.target.value)} maxLength={1200} placeholder={slides ? 'Одна мысль на слайд. Разделите мысли точками.' : 'Напишите несколько фраз или вставьте пример.'} />
        </label>
        <label>Источник {slides ? 'YouTube или Instagram' : 'YouTube'}<input className={field} value={url} onChange={e => setUrl(e.target.value)} maxLength={500} placeholder="Необязательно, https://…" /></label>
        {production && options.transcription && url.trim() && (writer !== 'manual' || !text.trim()) && !url.includes('instagram.com') &&
          <label className="flex items-center gap-2"><input type="checkbox" checked={speech} onChange={e => setSpeech(e.target.checked)} />Распознать речь YouTube на компьютере</label>}
        {transcribe && <label>Язык исходника<select className={field} value={language} onChange={e => setLanguage(e.target.value)}>
          <option value="auto">Определить автоматически</option>
          <option value="ru">Русский</option>
          <option value="en">Английский</option>
        </select></label>}
        {url && <p className="font-normal text-gray-500 text-xs">{transcribe
          ? 'До 15 минут. При первом запуске загрузится Whisper. ' + (writer === 'manual' ? 'Для озвучки возьмём начало расшифровки.' : 'Сценарист получит расшифровку и ваш текст.')
          : writer === 'manual' ? 'Используется ваш текст или, если он пуст, заголовок и описание источника.' : 'Сценарист получит ваш текст, заголовок и описание источника.'}</p>}
        <label className="flex items-center gap-2"><input type="checkbox" checked={later} onChange={e => setLater(e.target.checked)} />Собрать позже</label>
        {later && <label>Дата и время на этом компьютере<input className={field} type="datetime-local" value={at} onChange={e => setAt(e.target.value)} /></label>}
      </div>
      <div className="flex flex-col gap-3">
        <label>Сборка<select className={field} value={production ? 'production' : 'quick'} onChange={e => setProduction(e.target.value === 'production')}>
          <option value="production">По этапам · с проверками</option>
          <option value="quick">Быстрая · базовая графика</option>
        </select></label>
        {production && !slides && <label>Графика<select className={field} value={studio} onChange={e => setStudio(e.target.value)}>
          {options.studios?.includes('kinetic') && <option value="kinetic">Kinetic · Remotion</option>}
          {options.studios?.includes('crab') && <option value="crab">Краб · Remotion</option>}
          <option value="local">Титры и анимация · FFmpeg</option>
        </select></label>}
        <label>Сценарий<select className={field} value={writer} onChange={e=>setWriter(e.target.value)}>
          <option value="manual">Свой текст</option>
          {options.writers.map(w=><option key={w} value={w}>Написать через {w} API</option>)}
        </select></label>
        {!slides && <label>Голос<select className={field} value={paidVoice ? 'api' : 'local'} onChange={e=>setPaidVoice(e.target.value === 'api')}>
          <option value="local">eSpeak NG · на компьютере</option>
          {options.elevenlabs && <option value="api">ElevenLabs · по тарифу</option>}
        </select></label>}
        {paidVoice && <label>ID голоса ElevenLabs<input className={field} value={voice} onChange={e=>setVoice(e.target.value)} maxLength={128} /></label>}
        <label>Канал<select className={field} value={account} onChange={e=>setAccount(e.target.value)}>
          <option value="">Без привязки</option>
          {accounts?.map(a=><option key={a.id} value={a.id}>{a.title || a.nick || a.id}</option>)}
        </select></label>
        <p className="text-xs font-normal leading-relaxed text-gray-500">Канал привязывается только к этому заказу. Публикация запускается отдельно.</p>
        {!options.writers.length && <p className="text-xs font-normal leading-relaxed text-gray-500">Чтобы подключить ИИ-сценариста, добавьте ключ и название модели в .env и перезапустите цех.</p>}
      </div>
    </div>
    <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-gray-100 pt-4">
      {error ? <p role="alert" className="text-sm text-red-700">{error}</p> : <p className="text-xs text-gray-500">{paid ? 'Сервисы могут списать средства.' : 'Без платных вызовов'} · {slides ? 'PNG и MP4, 4:5' : 'MP4 со звуком, 9:16'}</p>}
      <Button disabled={busy || !canSend} onClick={submit} className="bg-blue-600 hover:bg-blue-700 text-white">
        {busy ? <Loader2 className="animate-spin" /> : <ArrowRight />}{later ? 'Добавить в расписание' : slides ? 'Собрать карусель' : 'Собрать ролик'}
      </Button>
    </div>
    {notice && <p role="status" className="mt-2 text-sm text-green-700">{notice}</p>}
    {schedule.error && <p role="alert" className="mt-2 text-sm text-red-700">{schedule.error}</p>}
    {schedule.data && <div className="mt-4 border-t pt-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium">Расписание сборки · {schedule.data.enabled ? 'включено' : 'выключено'}</span>
        <Button type="button" disabled={busy} variant="outline" size="sm" onClick={() => changeSchedule()}>{schedule.data.enabled ? 'Остановить расписание' : 'Включить расписание'}</Button>
      </div>
      {(later || schedule.data.entries.length > 0) && <p className="mt-1 text-xs text-gray-500">Нужны включённый компьютер и запущенный цех. При включении пропущенные задания стартуют сразу. Публикация остаётся ручной.</p>}
      <ul className="max-h-64 overflow-auto">{schedule.data.entries.map(entry => <li key={entry.id} className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t pt-2">
        <div><time>{new Date(entry.at).toLocaleString('ru-RU')}</time> · {entry.title} {entry.account && '· ' + entry.account}{entry.paid && ' · по тарифу'}
          {entry.error && <div className="text-red-700">{entry.error}</div>}</div>
        {entry.state === 'pending' && <Button disabled={busy} variant="outline" size="sm" onClick={() => changeSchedule(entry.id)}>Убрать</Button>}
        {entry.slug && <a className="text-blue-700" href={'#/' + (entry.kind === 'video' ? 'own-broll/' : 'carousels/') + entry.slug}>Открыть заказ</a>}
      </li>)}</ul>
    </div>}
  </section>
}
