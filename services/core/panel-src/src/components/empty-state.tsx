// Adapted from 21st.dev @serafimcloud/empty-state: three tilted icon tiles over a dashed card.
import type { LucideIcon } from 'lucide-react'
import { cn } from '@/lib/utils'

export function EmptyState({ title, description, icons = [], className }: { title: string; description: string; icons?: LucideIcon[]; className?: string }) {
  return (
    <div className={cn('bg-background border-border hover:border-border/80 text-center border-2 border-dashed rounded-xl p-14 w-full group transition duration-500 hover:bg-muted/50', className)}>
      <div className="flex justify-center isolate">
        {icons.length === 3 ? (
          <>
            <div className="bg-card size-12 grid place-items-center rounded-xl relative left-2.5 top-1.5 -rotate-6 shadow-lg ring-1 ring-border group-hover:-translate-x-5 group-hover:-rotate-12 group-hover:-translate-y-0.5 transition duration-500">
              {(() => { const I = icons[0]; return <I className="w-6 h-6 text-muted-foreground" /> })()}
            </div>
            <div className="bg-card size-12 grid place-items-center rounded-xl relative z-10 shadow-lg ring-1 ring-border group-hover:-translate-y-0.5 transition duration-500">
              {(() => { const I = icons[1]; return <I className="w-6 h-6 text-muted-foreground" /> })()}
            </div>
            <div className="bg-card size-12 grid place-items-center rounded-xl relative right-2.5 top-1.5 rotate-6 shadow-lg ring-1 ring-border group-hover:translate-x-5 group-hover:rotate-12 group-hover:-translate-y-0.5 transition duration-500">
              {(() => { const I = icons[2]; return <I className="w-6 h-6 text-muted-foreground" /> })()}
            </div>
          </>
        ) : null}
      </div>
      <h2 className="text-foreground font-medium mt-6">{title}</h2>
      <p className="text-sm text-muted-foreground mt-1 whitespace-pre-line">{description}</p>
    </div>
  )
}
