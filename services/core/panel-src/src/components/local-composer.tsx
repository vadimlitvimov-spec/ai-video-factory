import { useState } from 'react'
import { ArrowRight, Loader2, FileText } from 'lucide-react'
import { newKey, send } from '@/lib/api'
import { usePoll } from '@/lib/hooks'
import type { Account } from '@/lib/types'
import { Button } from '@/components/ui/button'

export type LocalOptions = { writers: string[]; elevenlabs: boolean; default_voice: string }
const field = 'mt-1.5 block w-full rounded-lg border border-gray-200 bg-white p-2.5 text-sm font-normal shadow-xs outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100'
const sample = 'Как получается короткое видео? Сначала пишем текст. Голос читает его по фразам. К каждой фразе добавляем титры и движение. Остаётся собрать всё в один ролик. Вот и результат!'

export function LocalComposer({ options, slides = false }: { options: LocalOptions; slides?: boolean }) {
  const [text, setText] = useState('')
  const [url, setUrl] = useState('')
  const [title, setTitle] = useState('')
  const [writer, setWriter] = useState('manual')
  const [account, setAccount] = useState('')
  const [paidVoice, setPaidVoice] = useState(false)
  const [voice, setVoice] = useState(options.default_voice)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const {data: accounts} = usePoll<Account[]>('/network/accounts', 30000)
  const paid = writer !== 'manual' || paidVoice
  const canSend = (text.trim() || url.trim()) && (!paidVoice || voice.trim())
  const submit = async () => {
    if (busy || !canSend) return
    if (paid && !window.confirm('Отправить текст выбранным сервисам? Возможны списания по вашим тарифам.')) return
    setBusy(true)
    setError('')
    try {
      const prefix = slides ? '/carousel' : '/own-broll'
      const body = { request_key: newKey(), title: title.trim(), text: text.trim(), url: url.trim(), writer,
        ...(account ? { account } : {}), ...(!slides ? { engine: 'local' } : {}), ...(paidVoice ? {voice_id: voice.trim()} : {}) }
      const result = await send(prefix + '/orders', body, prefix + '/requests/')
      if (!result.ok || !result.slug) throw new Error(result.error || 'Не удалось создать заказ.')
      location.hash = (slides ? '#/carousels/' : '#/own-broll/') + result.slug
    } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }
  return <section className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
    <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
      <h2 className="font-semibold">{slides ? 'Новая карусель' : 'Новый ролик'}</h2>
      <Button variant="outline" size="sm" onClick={() => {
        if ((text || title || url) && !window.confirm('Заменить введённый текст примером?')) return
        setText(sample); setTitle('От текста до видео'); setUrl(''); setWriter('manual'); setPaidVoice(false); setError('')
      }}><FileText />Вставить пример</Button>
    </div>
    <div className="grid gap-5 lg:grid-cols-[1.65fr_1fr] text-sm font-medium text-gray-800">
      <div className="flex flex-col gap-3">
        <label>Заголовок<input className={field} maxLength={100} value={title} onChange={e => setTitle(e.target.value)} placeholder="Можно оставить пустым" /></label>
        <label>{writer === 'manual' ? 'Готовый текст' : 'Тема и факты для сценариста'}<span className="float-right text-xs text-gray-400">{text.length} / 1200</span>
          <textarea className={field} rows={5} value={text} onChange={e => setText(e.target.value)} maxLength={1200} placeholder={slides ? 'Одна мысль на слайд. Разделите мысли точками.' : 'Напишите несколько фраз или вставьте пример.'} />
        </label>
        <label>Источник {slides ? 'YouTube или Instagram' : 'YouTube'}<input className={field} value={url} onChange={e => setUrl(e.target.value)} maxLength={500} placeholder="Необязательно, https://…" /></label>
        {url && <p className="font-normal text-gray-500 text-xs">{writer === 'manual' ? 'Без сценариста используется ваш текст или, если он пуст, заголовок и описание источника.' : 'Сценарист получит ваш текст, заголовок и описание источника.'}</p>}
      </div>
      <div className="flex flex-col gap-3">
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
        {busy ? <Loader2 className="animate-spin" /> : <ArrowRight />}{slides ? 'Собрать карусель' : 'Собрать ролик'}
      </Button>
    </div>
  </section>
}
