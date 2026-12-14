// Classic form card: inputs with a start icon (21st.dev @originui/input) and shadcn selects.
import { Link2, Loader2, Megaphone, Plus } from 'lucide-react'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { cn } from '@/lib/utils'
import { ENGINES, useNewOrder, type Option } from './use-new-order'

const NONE = '__default'

function Field({ label, children, className = '' }: { label: string; children: React.ReactNode; className?: string }) {
  return <label className={`flex flex-col gap-2 text-sm font-medium text-gray-700 ${className}`}>{label}{children}</label>
}

function Pick({ options, value, onChange }: { options: Option[]; value: string; onChange: (v: string) => void }) {
  return (
    <Select value={value || NONE} onValueChange={v => onChange(v === NONE ? '' : v)}>
      <SelectTrigger className="w-full h-10 bg-white"><SelectValue /></SelectTrigger>
      <SelectContent>
        {options.map(o => (
          <SelectItem key={o.id || NONE} value={o.id || NONE} disabled={o.disabled}>
            {o.name}{o.hint && <span className="text-muted-foreground"> · {o.hint}</span>}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

const inputCls = 'h-10 w-full rounded-md border border-input bg-white ps-9 pe-3 text-sm shadow-xs outline-none transition focus-visible:border-blue-500 focus-visible:ring-[3px] focus-visible:ring-blue-500/20 placeholder:text-gray-400'

export function ComposerB() {
  const f = useNewOrder()
  return (
    <Card className="bg-white border-gray-200 shadow-sm gap-4">
      <CardHeader>
        <CardTitle className="text-gray-900">Новый ролик</CardTitle>
        <CardDescription>Ссылка на донора → готовый ролик. Голос и аватар оплачиваются один раз, после проверки сценария.</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] gap-x-6 gap-y-4">
          <div className="flex flex-col gap-4">
            <Field label="Ссылка на ролик-донор YouTube">
              <div className="relative">
                <Link2 className="pointer-events-none absolute inset-y-0 start-3 my-auto size-4 text-gray-400" />
                <input className={inputCls} value={f.url} onChange={e => f.setUrl(e.target.value)} placeholder="https://youtube.com/shorts/…" />
              </div>
            </Field>
            <Field label="Запасной призыв — если подарок не успеет">
              <div className="relative">
                <Megaphone className="pointer-events-none absolute inset-y-0 start-3 my-auto size-4 text-gray-400" />
                <input className={inputCls} value={f.cta} onChange={e => f.setCta(e.target.value)} />
              </div>
              <span className="text-xs font-normal text-gray-500">Обычно призыв со словом-подарком ставится сам: «Напиши «слово» в комментариях — пришлю …». Этот — только если подарка нет.</span>
            </Field>
            <Field label="Пожелания агенту (необязательно)">
              <textarea rows={2} value={f.notes} onChange={e => f.setNotes(e.target.value)}
                className="w-full rounded-md border border-input bg-white px-3 py-2 text-sm shadow-xs outline-none focus-visible:border-blue-500 focus-visible:ring-[3px] focus-visible:ring-blue-500/20" />
            </Field>
          </div>
          <div className="flex flex-col gap-4 rounded-lg bg-gray-50 border border-gray-100 p-4">
            <div className="flex flex-col gap-2 text-sm font-medium text-gray-700">Через что делать
              <div role="radiogroup" className="grid grid-cols-3 gap-1 rounded-md border border-gray-200 bg-white p-1">
                {ENGINES.map(e => (
                  <button key={e.id} type="button" role="radio" aria-checked={f.engine === e.id} onClick={() => f.setEngine(e.id)}
                    className={cn('flex flex-col items-center rounded px-1 py-1.5 leading-tight transition',
                      f.engine === e.id ? 'bg-blue-600 text-white shadow-sm' : 'text-gray-700 hover:bg-gray-100')}>
                    <span className="text-sm font-semibold">{e.name}</span>
                    <span className={cn('text-[11px] font-normal', f.engine === e.id ? 'text-blue-100' : 'text-gray-500')}>{e.hint}</span>
                  </button>
                ))}
              </div>
            </div>
            {f.hasAccounts && <Field label="Аккаунт"><Pick options={f.accountOptions} value={f.account} onChange={f.setAccount} /></Field>}
            <Field label="Ведущий HeyGen"><Pick options={f.looks} value={f.look} onChange={f.setLook} /></Field>
            <Field label="Голос ElevenLabs"><Pick options={f.voices} value={f.voice} onChange={f.setVoice} /></Field>
          </div>
        </div>
        <div className="mt-5 flex items-center justify-between gap-4 border-t border-gray-100 pt-4">
          <p className="text-sm text-destructive min-h-5">{f.error}</p>
          <Button onClick={f.submit} disabled={f.busy} className="bg-blue-600 hover:bg-blue-700 text-white">
            {f.busy ? <Loader2 className="animate-spin" /> : <Plus />} Создать ролик
          </Button>
        </div>
      </CardContent>
    </Card>
  )
}
