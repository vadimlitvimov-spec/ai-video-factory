import type { OrderState } from './types'

export const when = (v?: string | null) =>
  v ? new Date(v).toLocaleString('ru-RU', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''

export const minutes = (m?: number | null) =>
  m == null || m < 0 ? '' : m < 60 ? `${m} мин` : `${Math.floor(m / 60)} ч ${m % 60} мин`

export const sizeMb = (b: number) => `${(b / 1024 ** 2).toFixed(1).replace('.', ',')} МБ`

export const pct = (v: number) => `${String(v).replace('.', ',')}%`

export type Tone = 'run' | 'ok' | 'warn' | 'bad' | 'idle'
export const STATES: Record<OrderState, [Tone, string]> = {
  starting: ['idle', 'Запускается'], queued: ['idle', 'В очереди'], running: ['run', 'В работе'],
  waiting_chat: ['warn', 'Ждёт режиссёра'], waiting_limit: ['warn', 'Ждёт лимит'], question: ['warn', 'Нужен ответ'], completed: ['ok', 'Готово'],
  failed: ['bad', 'Нужна помощь'], stopped: ['idle', 'Остановлен'], not_started: ['idle', 'Не запускался'],
}
export const ACTIVE: OrderState[] = ['starting', 'queued', 'running', 'waiting_chat', 'waiting_limit']
