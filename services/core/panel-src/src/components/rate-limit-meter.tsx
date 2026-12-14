// Adapted from 21st.dev @astralyxdev/rate-limit-meter: remaining is the headline,
// the reset time is as prominent as the count, the tick marks how far the window has got.
import { cn } from '@/lib/utils'

const resetTime = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'Europe/Moscow', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
})

export function RateLimitMeter({ label, usedPercent, resetAt, windowMinutes, className, compact = false }: {
  label: string; usedPercent: number | null; resetAt?: string; windowMinutes?: number; className?: string; compact?: boolean
}) {
  const now = new Date()
  const remaining = usedPercent == null ? null : Math.max(0, 100 - usedPercent)
  const parsedReset = resetAt ? new Date(resetAt) : undefined
  const reset = parsedReset && Number.isFinite(parsedReset.getTime()) ? parsedReset : undefined
  const resetLabel = reset
    ? `${reset > now ? 'сброс' : 'сброс ожидался'} ${resetTime.format(reset)} МСК`
    : 'Время сброса не получено'
  const secondsLeft = reset ? (reset.getTime() - now.getTime()) / 1000 : undefined
  const elapsed = windowMinutes && secondsLeft !== undefined ? Math.min(1, Math.max(0.0001, (windowMinutes * 60 - secondsLeft) / (windowMinutes * 60))) : undefined
  const willExhaust = remaining != null && elapsed !== undefined && remaining > 0 && (100 - remaining) / elapsed > 100
  const tone = remaining == null ? 'var(--muted-foreground)' : remaining <= 0 ? 'var(--destructive)' : remaining < 15 || willExhaust ? 'var(--amber)' : 'var(--green)'
  if (compact) return (
    <div className={cn('flex flex-col gap-1.5 rounded-xl border bg-card px-4 py-2.5 shadow-xs', className)}
      title={willExhaust ? 'При текущем темпе лимит кончится раньше сброса' : undefined}>
      <div className="flex flex-wrap items-baseline gap-2 text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="ms-auto font-semibold tabular-nums text-sm" style={{ color: tone }}>{remaining == null ? '—' : `${remaining}%`}</span>
        <span className="text-muted-foreground">· {resetLabel}</span>
      </div>
      <div className="bg-secondary relative h-1 w-full overflow-hidden rounded-full">
        <div className="h-full rounded-full" style={{ width: `${remaining ?? 0}%`, background: tone }} />
        {elapsed !== undefined && <span aria-hidden className="bg-foreground/40 absolute inset-y-0 w-px" style={{ insetInlineStart: `${(1 - elapsed) * 100}%` }} />}
      </div>
    </div>
  )
  return (
    <div className={cn('flex flex-col gap-2 rounded-xl border bg-card p-4 shadow-xs animate-in fade-in', compact && 'p-3 gap-1.5', className)}>
      <div className="flex flex-wrap items-baseline gap-x-2">
        <span className="text-muted-foreground text-xs font-medium">{label}</span>
        <span className="text-muted-foreground ms-auto text-xs">{resetLabel}</span>
      </div>
      <p className="flex items-baseline gap-1.5">
        <span className={cn('font-semibold tabular-nums', compact ? 'text-xl' : 'text-2xl')} style={{ color: tone }}>
          {remaining == null ? '—' : `${remaining}%`}
        </span>
        <span className="text-muted-foreground text-xs tabular-nums">осталось</span>
      </p>
      <div role="meter" aria-valuenow={remaining ?? undefined} aria-valuemin={0} aria-valuemax={100} aria-label={label}
        className="bg-secondary relative h-1.5 w-full overflow-hidden rounded-full">
        <div className="h-full transition-[width] duration-300 rounded-full" style={{ width: `${remaining ?? 0}%`, background: tone }} />
        {elapsed !== undefined && <span aria-hidden className="bg-foreground/40 absolute inset-y-0 w-px" style={{ insetInlineStart: `${(1 - elapsed) * 100}%` }} />}
      </div>
      {willExhaust && <p className="text-xs" style={{ color: 'var(--amber)' }}>При текущем темпе лимит кончится раньше сброса.</p>}
    </div>
  )
}
