import { CalendarDays, ChartColumn, Database, Film, GalleryHorizontalEnd, ImagePlus, Megaphone, Share2, Wallet, type LucideIcon } from 'lucide-react'

export type NavItem = { id: string; title: string; icon: LucideIcon; href: string; badge?: number | string }
export type NavGroup = { heading: string; items: NavItem[] }

// Owner 2026-10-19: the old Factory mode is out of the menu; its old links still open the classic panel (App.tsx LEGACY).
// «Настройки» removed the same day («ничего не показывают нормального»): #/system now falls back to #/own-broll.
export const navGroups = (running: { video: number; carousel: number }): NavGroup[] => [
  { heading: 'Производство', items: [
    { id: 'own-broll', title: 'Свой B-roll', icon: Film, href: '#/own-broll', badge: running.video || undefined },
    { id: 'carousels', title: 'Карусели', icon: GalleryHorizontalEnd, href: '#/carousels', badge: running.carousel || undefined },
  ] },
  // owner 2026-10-19: a separate section built with GPT, not tied to the others (pages/images.tsx)
  { heading: 'Изображения', items: [
    { id: 'images', title: 'Генерация изображений', icon: ImagePlus, href: '#/images' },
  ] },
  { heading: 'Публикация', items: [
    { id: 'plan', title: 'Контент-план', icon: CalendarDays, href: '#/plan' },  // owner 2026-10-24
    { id: 'channel', title: 'Канал', icon: Megaphone, href: '#/channel' },  // owner 2026-10-28: the crab's Telegram channel
    { id: 'network', title: 'Сеть аккаунтов', icon: Share2, href: '#/network' },
    { id: 'donors', title: 'База доноров', icon: Database, href: '#/donors' },  // owner 2026-10-23
    { id: 'stats', title: 'Статистика', icon: ChartColumn, href: '#/stats' },  // owner 2026-10-19
  ] },
  { heading: 'Система', items: [
    { id: 'costs', title: 'Лимиты и расходы', icon: Wallet, href: '#/costs' },
  ] },
]
