// Adapted from 21st.dev @javierdev0/order-tracking: vertical steps with a connecting line.
import { CheckCircle2, Circle, CircleAlert, CircleDotDashed, CirclePause, Hourglass } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { Step } from '@/lib/types'

// Light video orders send each step's real status (store.live); carousels and old orders fall back to the first open step.
export function OrderTracking({ steps, live }: { steps: Pick<Step, 'title' | 'done' | 'status' | 'note'>[]; live: boolean }) {
  const firstOpen = steps.findIndex(s => !s.done)
  return (
    <div className="w-full">
      {steps.map((step, i) => {
        const status = step.status || (step.done ? 'done' : i === firstOpen && live ? 'active' : 'todo')
        const note = step.note || (!step.status && status === 'active' ? 'сейчас' : '')
        return (
          <div key={i} className="flex">
            <div className="flex flex-col items-center">
              {status === 'done' ? <CheckCircle2 className="h-5 w-5 shrink-0 text-blue-600" />
                : status === 'active' ? <CircleDotDashed className="h-5 w-5 shrink-0 text-blue-600 animate-[spin_3s_linear_infinite]" />
                : status === 'waiting' ? <Hourglass className="h-5 w-5 shrink-0 text-amber-600" />
                : status === 'stalled' ? <CircleAlert className="h-5 w-5 shrink-0 text-red-600" />
                : status === 'stopped' ? <CirclePause className="h-5 w-5 shrink-0 text-gray-500" />
                : <Circle className="h-5 w-5 shrink-0 text-gray-300" />}
              {i < steps.length - 1 && <div className={cn('w-[1.5px] grow min-h-3', steps[i + 1].done ? 'bg-blue-600/70' : 'bg-gray-200')} />}
            </div>
            <div className="ml-3 pb-3.5">
              <p className={cn('text-sm leading-5', status === 'done' ? 'font-medium text-gray-900'
                : status === 'active' ? 'font-semibold text-blue-700'
                : status === 'waiting' ? 'font-semibold text-amber-700'
                : status === 'stalled' ? 'font-semibold text-red-700'
                : status === 'stopped' ? 'font-semibold text-gray-700' : 'text-gray-400')}>{step.title}</p>
              {note && <p className="text-xs text-gray-500">{note}</p>}
            </div>
          </div>
        )
      })}
    </div>
  )
}
