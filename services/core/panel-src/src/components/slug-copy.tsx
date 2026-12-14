// Owner 2026-11-21: «можно указывать хоть где то эти номера заказов в панели» — the order's slug
// (net-20261122-creator-beta-video-r1), small and grey; a click copies it.
import type { MouseEvent } from 'react'
import { Copy } from 'lucide-react'
import { toast } from 'sonner'
import { cn } from '@/lib/utils'

async function copyText(text: string) {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // http without a secure context: the old way
    const area = document.createElement('textarea')
    area.value = text
    area.style.position = 'fixed'
    area.style.opacity = '0'
    document.body.appendChild(area)
    area.select()
    const ok = document.execCommand('copy')
    area.remove()
    return ok
  }
}

export function SlugCopy({ slug, className }: { slug: string; className?: string }) {
  // a span, not a button: on a list card it sits inside the card's link
  const copy = async (e: MouseEvent) => {
    e.preventDefault()
    e.stopPropagation()
    if (await copyText(slug)) toast.success(`Номер заказа скопирован: ${slug}`)
    else toast.error('Не удалось скопировать — выделите номер вручную')
  }
  return (
    <span role="button" tabIndex={0} title="Номер заказа — нажмите, чтобы скопировать" onClick={copy}
      onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') copy(e as unknown as MouseEvent) }}
      className={cn('inline-flex min-w-0 max-w-full cursor-pointer items-center gap-1 font-mono text-[11px] text-gray-400 hover:text-gray-700', className)}>
      <span className="truncate select-all">{slug}</span><Copy className="size-3 shrink-0" />
    </span>
  )
}
