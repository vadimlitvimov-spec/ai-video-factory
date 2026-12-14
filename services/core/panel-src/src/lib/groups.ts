import type { OrderItem, OrderState } from './types'

// Owner 2026-10-17: reruns and probes of one donor are one card. It shows an order that needs the owner or is
// still being made, else the main version (marked on the order page), else the newest delivered one.
const BUSY: OrderState[] = ['question', 'starting', 'queued', 'running', 'waiting_limit']
const newest = (key: (o: OrderItem) => string) => (a: OrderItem, b: OrderItem) => key(b).localeCompare(key(a)) || b.slug.localeCompare(a.slug)

export interface Group { lead: OrderItem; others: OrderItem[] }

// Keeps the list's order: a group stands where its newest order stood.
export function donorGroups(list: OrderItem[]): Group[] {
  const by = new Map<string, OrderItem[]>()
  for (const o of list) {
    const key = o.video_id || o.slug
    by.set(key, [...(by.get(key) || []), o])
  }
  return [...by.values()].map(all => {
    const lead = [...all.filter(o => BUSY.includes(o.state))].sort(newest(o => o.created_at || ''))[0]
      || all.find(o => o.main)
      || [...all.filter(o => o.delivered_at)].sort(newest(o => o.delivered_at || ''))[0]
      || [...all].sort(newest(o => o.created_at || ''))[0]
    return { lead, others: all.filter(o => o !== lead) }
  })
}

export const plural = (n: number, one: string, few: string, many: string) => {
  const a = n % 10, b = n % 100
  return a === 1 && b !== 11 ? one : a >= 2 && a <= 4 && (b < 12 || b > 14) ? few : many
}
