import { useEffect, useMemo, useState } from 'react'
import { toast } from 'sonner'
import { api, newKey, send } from '@/lib/api'
import type { Account, Presenters } from '@/lib/types'

export const DEFAULT_CTA = 'А полный разбор выложил у себя в Телеграме.'
export type Option = { id: string; name: string; hint?: string; disabled?: boolean }
// Owner 2026-10-19: «выбор через что делать — GPT, Claude в двух вариантах, посильнее и полегче»
export type Engine = 'gpt' | 'skill-claude' | 'studio-claude'
export const ENGINES: { id: Engine; name: string; hint: string }[] = [
  { id: 'gpt', name: 'GPT', hint: 'как сейчас' },
  { id: 'skill-claude', name: 'GPT + Claude', hint: 'графика по скилу' },
  { id: 'studio-claude', name: 'Студия', hint: 'мультик студии' },
]

// Form state and submit for «Новый ролик» — same request as the classic panel.
export function useNewOrder() {
  const [url, setUrl] = useState('')
  const [cta, setCta] = useState(DEFAULT_CTA)
  const [notes, setNotes] = useState('')
  const [account, setAccount] = useState('')
  const [look, setLook] = useState('')
  const [voice, setVoice] = useState('')
  const [engine, setEngine] = useState<Engine>('gpt')
  const [presenters, setPresenters] = useState<Presenters | null>(null)
  const [accounts, setAccounts] = useState<Account[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api<Presenters>('/own-broll/presenters').then(setPresenters).catch(() => setPresenters(null))
    api<Account[] | { accounts: Account[] }>('/network/accounts')
      .then(d => setAccounts((Array.isArray(d) ? d : d.accounts || []).filter(a => /^[a-z0-9][a-z0-9-]{1,31}$/.test(a.id))))
      .catch(() => setAccounts([]))
  }, [])

  const looks: Option[] = useMemo(() => {
    if (!presenters) return [{ id: '', name: 'по умолчанию' }]
    return [{ id: '', name: presenters.default.look_name, hint: 'по умолчанию' },
      ...presenters.avatars.items.filter(a => a.id !== presenters.default.look_id)
        .map(a => ({ id: a.id, name: a.name, disabled: !a.available, hint: a.available ? undefined : 'не готов' }))]
  }, [presenters])

  const voices: Option[] = useMemo(() => {
    if (!presenters) return [{ id: '', name: 'по умолчанию' }]
    const own = presenters.look_voices[look || presenters.default.look_id] || presenters.default.voice_id
    const name = (id: string) => (presenters.voices.items.find(v => v.id === id)?.name || (id === presenters.default.voice_id ? presenters.default.voice_name : id)).trim()
    return [{ id: '', name: name(own), hint: 'по умолчанию' },
      ...presenters.voices.items.filter(v => v.id !== own).map(v => ({ id: v.id, name: name(v.id) }))]
  }, [presenters, look])

  useEffect(() => { if (!voices.some(v => v.id === voice)) setVoice('') }, [voices, voice])

  const accountOptions: Option[] = [{ id: '', name: 'Без аккаунта', hint: 'как раньше' },
    ...accounts.map(a => ({ id: a.id, name: a.nick ? '@' + a.nick : a.title || a.id, hint: a.nick ? a.title : undefined }))]

  const valid = /^https:\/\/((www|m)\.)?(youtube\.com|youtu\.be)\//.test(url.trim())

  async function submit() {
    setError('')
    if (!valid) { setError('Нужна ссылка на ролик YouTube: https://youtube.com/… или https://youtu.be/…'); return }
    setBusy(true)
    const body: Record<string, unknown> = { request_key: newKey(), url: url.trim(), cta: cta.trim() || DEFAULT_CTA, notes: notes.trim() }
    if (account) body.account = account
    if (look) body.look_id = look
    if (voice) body.voice_id = voice
    body.engine = engine
    try {
      const r = await send<any>('/own-broll/orders', body)
      if (r.ok === false) { setError(r.error || 'Заказ не запущен.'); return }
      setUrl(''); setNotes('')
      toast.success(r.queued ? `Заказ в очереди (${r.position}-й) — стартует сам` : 'Заказ запущен — агент начал работу')
      location.hash = '#/own-broll/' + r.slug
    } catch (e: any) { setError(e.message) } finally { setBusy(false) }
  }

  return { url, setUrl, cta, setCta, notes, setNotes, account, setAccount, look, setLook, voice, setVoice, engine, setEngine,
    looks, voices, accountOptions, hasAccounts: accounts.length > 0, valid, error, busy, submit }
}
