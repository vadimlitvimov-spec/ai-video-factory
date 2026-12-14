// Status colours follow 21st.dev @isaiahbjork/agent-plan.
import { STATES, type Tone } from '@/lib/format'
import type { OrderState } from '@/lib/types'

const tones: Record<Tone, string> = {
  run: 'bg-blue-100 text-blue-700 dark:bg-blue-500/15 dark:text-blue-300',
  ok: 'bg-green-100 text-green-700 dark:bg-green-500/15 dark:text-green-300',
  warn: 'bg-yellow-100 text-yellow-800 dark:bg-yellow-500/15 dark:text-yellow-300',
  bad: 'bg-red-100 text-red-700 dark:bg-red-500/15 dark:text-red-300',
  idle: 'bg-muted text-muted-foreground',
}
const dots: Record<Tone, string> = { run: 'bg-blue-500 animate-pulse', ok: 'bg-green-500', warn: 'bg-yellow-500', bad: 'bg-red-500', idle: 'bg-zinc-400' }

export function StatusChip({ state, className = '', overlay = false }: { state: OrderState; className?: string; overlay?: boolean }) {
  const [tone, label] = STATES[state] || ['idle', state]
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${overlay ? 'bg-black/60 text-white backdrop-blur-md' : tones[tone]} ${className}`}>
      <span className={`size-1.5 rounded-full ${dots[tone]}`} />{label}
    </span>
  )
}
