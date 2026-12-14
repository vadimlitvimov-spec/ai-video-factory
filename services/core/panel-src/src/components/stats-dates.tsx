import { useState } from 'react'
import { CalendarDays, ChevronDown } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { cn } from '@/lib/utils'

export interface StatsRange { start: string; end: string }

const shortDate = new Intl.DateTimeFormat('ru-RU', {
  day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC',
})

export function rangeTitle({ start, end }: StatsRange) {
  const first = new Date(start + 'T12:00:00Z')
  return start === end ? shortDate.format(first) : shortDate.formatRange(first, new Date(end + 'T12:00:00Z'))
}

export function StatsDates({ value, earliest, today, onChange }: {
  value: StatsRange; earliest?: string; today: string; onChange: (range: StatsRange) => void
}) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState(value)
  const [single, setSingle] = useState(value.start === value.end)
  const end = single ? draft.start : draft.end
  const reversed = Boolean(draft.start && end && draft.start > end)
  const error = reversed ? 'Конец периода должен быть в день начала или позже.'
    : earliest && draft.start && draft.start < earliest ? `История доступна с ${shortDate.format(new Date(earliest + 'T12:00:00Z'))}.`
    : draft.start > today || end > today ? 'Выберите сегодняшнюю или прошедшую дату.' : ''
  const valid = Boolean(draft.start && end && !error)
  function toggle(next: boolean) {
    if (next) {
      setDraft(value)
      setSingle(value.start === value.end)
    }
    setOpen(next)
  }

  return <Popover open={open} onOpenChange={toggle}>
    <PopoverTrigger asChild>
      <Button variant="outline" aria-label={`Выбрать даты: ${rangeTitle(value)}`}>
        <CalendarDays aria-hidden="true" />{rangeTitle(value)}<ChevronDown aria-hidden="true" className="size-3.5 text-gray-500" />
      </Button>
    </PopoverTrigger>
    <PopoverContent align="end" aria-label="Выбор дат" className="w-72 max-w-[calc(100vw-2rem)] bg-white">
      <form className="space-y-3" onSubmit={event => {
        event.preventDefault()
        if (valid) {
          onChange({ start: draft.start, end })
          setOpen(false)
        }
      }}>
        <div role="group" aria-label="Режим выбора" className="flex rounded-lg bg-gray-100 p-1">
          {['Один день', 'Период'].map((label, index) => {
            const isDay = index === 0
            return <button type="button" key={label} aria-pressed={single === isDay}
              className={cn('flex-1 rounded-md px-2 py-1.5 text-sm', single === isDay ? 'bg-white font-medium text-gray-900 shadow-sm' : 'text-gray-600')}
              onClick={() => {
                if (single === isDay) return
                if (isDay) setDraft({ start: draft.end || draft.start, end: draft.end })
                else setDraft({ start: draft.start, end: draft.start })
                setSingle(isDay)
              }}>{label}</button>
          })}
        </div>
        <label className="block space-y-1 text-sm text-gray-700"><span>{single ? 'Дата' : 'С'}</span>
          <Input type="date" required min={earliest} max={today} value={draft.start}
            onChange={e => setDraft({ ...draft, start: e.target.value })} />
        </label>
        {!single && <label className="block space-y-1 text-sm text-gray-700"><span>По</span>
          <Input type="date" required min={draft.start || earliest} max={today} value={draft.end}
            aria-invalid={reversed || undefined} onChange={e => setDraft({ ...draft, end: e.target.value })} />
        </label>}
        {error && <p role="alert" className="text-xs text-red-600">{error}</p>}
        <Button type="submit" disabled={!valid} className="w-full bg-blue-600 text-white hover:bg-blue-700">Применить</Button>
      </form>
    </PopoverContent>
  </Popover>
}
