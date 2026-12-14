export type OrderState = 'starting' | 'queued' | 'running' | 'waiting_chat' | 'waiting_limit' | 'question' | 'completed' | 'failed' | 'stopped' | 'not_started'

export interface Window { id: string; title: string; percent: number; resets_at?: string; resets?: number }
export interface Consumption {
  provider: string; status: string; windows: Window[]; agent_minutes: number; agent_turns: number; critics: number
  api_equivalent_usd: number | null; tokens?: { input: number; cached_input: number; output: number }; note: string
}
export interface Step { key: string; title: string; done: boolean; status?: 'done' | 'active' | 'waiting' | 'stalled' | 'stopped' | 'todo'; note?: string }
export interface Live {
  mode: 'working' | 'waiting' | 'stalled' | 'stopped'; step: string; title: string; who: string; text: string; since: string | null
  moved_at: string | null; until?: string; background: string[]; agents: { tag: string; name: string; model: string; moved_at: string | null }[]
}
export interface Version {
  title: string; url: string; download_url: string; bytes: number; sha256: string; cover_url?: string; speed?: number; delivered_at?: string
}
export interface OrderItem {
  slug: string; url: string; video_id: string; title: string; donor_title: string; author: string; engine?: string; created_at: string
  elapsed_minutes: number | null; state: OrderState; current: string; live: Live | null; queue_position: number | null; trashed: boolean
  presenter: { avatar: string; voice: string } | null; progress: { done: number; total: number }; question: string | null
  limit_resume_after: string | null; limit_provider: string; last_message: string; versions: number
  consumption: Consumption | null; thumb: { kind: 'donor' | 'delivered' | string; url: string } | null
  delivered_at: string | null; note: string; main: boolean; rating: number | null
}
export interface Order extends Omit<OrderItem, 'versions'> {
  versions: Version[]; steps: Step[]; messages: string[]; report: string | null; agent: string; notes: string; own_cta: string
  reviews: Record<string, string | null>; paid: Record<'voice' | 'avatar', { succeeded: number; takes: number }>
}
export interface OrderList {
  local?: import('@/components/local-composer').LocalOptions
  items: OrderItem[]; trash_count: number; dispatcher: boolean; agent: string; provider: string
  subscription: { provider: string; observed_at: string; stale: boolean; windows: Window[] } | null
}
export interface Limits {
  derived?: { weekly_percent: number; reset_hours: number; reset_text: string }
  limits: { at: string; codex: { ok: boolean; resets_at: string; used_percent: number; window_minutes: number }; disk?: { free_gb: number; used_percent: number }; orders?: { video_running: number; video_queued: number; carousel_running: number } }
  providers: { heygen?: { ok: boolean; remaining: number }; elevenlabs?: { ok: boolean; remaining: number; limit: number }; voice_worker?: { ok: boolean; age_minutes: number } }
}
export interface Presenters {
  default: { look_id: string; look_name: string; voice_id: string; voice_name: string }
  avatars: { status: string; message?: string; items: { id: string; name: string; available: boolean }[] }
  voices: { status: string; message?: string; items: { id: string; name: string }[] }
  look_voices: Record<string, string>
}
export interface Account { id: string; nick?: string; title?: string }
