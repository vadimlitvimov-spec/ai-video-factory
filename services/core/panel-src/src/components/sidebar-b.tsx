// Adapted from 21st.dev @uniquesonu/dashboard-with-collapsible-sidebar.
import { useState } from 'react'
import { ChevronsRight, ExternalLink, LogOut } from 'lucide-react'
import { toast } from 'sonner'
import { api } from '@/lib/api'
import { navGroups, type NavItem } from './nav'

function Option({ item, active, open, external }: { item: NavItem; active: string; open: boolean; external?: boolean }) {
  const isSelected = active === item.id
  return (
    <a href={item.href} title={open ? undefined : item.title}
      className={`relative flex h-10 w-full items-center rounded-md transition-all duration-200 ${
        isSelected
          ? 'bg-blue-50 text-blue-700 shadow-sm border-l-2 border-blue-500'
          : external ? 'text-gray-400 hover:bg-gray-50 hover:text-gray-700' : 'text-gray-600 hover:bg-gray-50 hover:text-gray-900'}`}>
      <div className="grid h-full w-12 shrink-0 place-content-center"><item.icon className="h-4 w-4" /></div>
      {open && <span className="text-sm font-medium truncate">{item.title}</span>}
      {open && external && <ExternalLink className="ms-auto me-3 size-3 opacity-60" />}
      {item.badge != null && open && !external && (
        <span className="absolute right-3 flex h-5 min-w-5 px-1 items-center justify-center rounded-full bg-blue-500 text-xs text-white font-medium">{item.badge}</span>
      )}
    </a>
  )
}

export function SidebarB({ active, running, online }: { active: string; running: { video: number; carousel: number }; online: boolean }) {
  const [open, setOpen] = useState(() => localStorage.getItem('ceh.sidebar') !== 'closed')
  const toggle = () => { setOpen(!open); try { localStorage.setItem('ceh.sidebar', open ? 'closed' : 'open') } catch {} }
  const logout = async () => { try { await api('/logout', { method: 'POST', body: '{}' }); location.href = '/' } catch (e: any) { toast.error(e.message) } }
  return (
    <nav className={`sticky top-0 h-screen shrink-0 border-r transition-all duration-300 ease-in-out ${open ? 'w-64' : 'w-16'} border-gray-200 bg-white p-2 shadow-sm flex flex-col`}>
      <div className="mb-3 border-b border-gray-200 pb-3">
        <a href="#/own-broll" className="flex items-center gap-3 rounded-md p-2">
          <div className="grid size-10 shrink-0 place-content-center rounded-lg bg-brand text-brand-foreground font-bold text-lg shadow-sm">Ц</div>
          {open && (
            <div>
              <span className="block text-sm font-semibold text-gray-900">Цех</span>
              <span className="block text-xs text-gray-500">Видеостудия</span>
            </div>
          )}
        </a>
      </div>
      <div className="flex-1 overflow-y-auto space-y-4 [scrollbar-width:thin]">
        {navGroups(running).map(g => (
          <div key={g.heading} className="space-y-1">
            {open ? <div className="px-3 pt-1 pb-1 text-[11px] font-medium text-gray-500 uppercase tracking-wide">{g.heading}</div> : <div className="mx-3 border-t border-gray-100" />}
            {g.items.map(item => <Option key={item.id} item={item} active={active} open={open} external={item.href.startsWith('/')} />)}
          </div>
        ))}
      </div>
      <div className="border-t border-gray-200 pt-1">
        {open && (
          <div className="flex items-center gap-2 px-3 py-2 text-xs text-gray-500">
            <span className={`size-1.5 rounded-full ${online ? 'bg-emerald-500' : 'bg-amber-500'}`} />
            {online ? 'Сервер подключён' : 'Нет связи с сервером'}
          </div>
        )}
        <button onClick={logout} title={open ? undefined : 'Выйти'} className="flex h-10 w-full items-center rounded-md text-gray-600 hover:bg-gray-50 hover:text-gray-900">
          <div className="grid h-full w-12 shrink-0 place-content-center"><LogOut className="h-4 w-4" /></div>
          {open && <span className="text-sm font-medium">Выйти</span>}
        </button>
        <button onClick={toggle} className="flex h-10 w-full items-center rounded-md text-gray-600 hover:bg-gray-50">
          <div className="grid h-full w-12 shrink-0 place-content-center">
            <ChevronsRight className={`h-4 w-4 transition-transform duration-300 text-gray-500 ${open ? 'rotate-180' : ''}`} />
          </div>
          {open && <span className="text-sm font-medium">Свернуть</span>}
        </button>
      </div>
    </nav>
  )
}
