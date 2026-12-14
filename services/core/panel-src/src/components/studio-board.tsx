// Owner 2026-11-15: «добавь чтобы отображалась раскадровка и показывались какие сцены сделаны (именно картинками)
// чтобы можно было шторку условную опустить и увидеть». Data: GET /api/own-broll/orders/<slug>/studio
// (controlroom/own_broll/studio_board.py): scenes of storyboard.md, «код готов» from PROGRESS.md, frames per scene.
import { useState } from 'react'
import { Check, ChevronDown, Clock, ImageOff, Loader2 } from 'lucide-react'
import { usePoll } from '@/lib/hooks'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'

interface Frame { src: 'still' | 'final'; at: string; url: string; full: string }
interface Scene {
  id: string; start: number | null; end: number | null; phrase: string; idea: string; seen: string
  done: boolean; what: string; left: string; frames: Frame[]
}
interface Board {
  studio: boolean; phase?: string; phase_title?: string; storyboard_ready?: boolean
  storyboard_rounds?: number; storyboard_passed?: boolean; review_rounds?: number; review_passed?: boolean
  rendered?: boolean; still_count?: number; done?: number; total?: number; scenes?: Scene[]; storyboard_text?: string
}

const OPEN_KEY = 'ceh.studio-board.open'
const remembered = () => { try { return localStorage.getItem(OPEN_KEY) === '1' } catch { return false } }
const sec = (v: number | null) => v == null ? '?' : v.toFixed(1).replace('.', ',')
const WORKING = ['video', 'chapters']

function Status({ scene, current }: { scene: Scene; current: boolean }) {
  if (scene.done) return <span className="inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700"><Check className="size-3" />готова</span>
  if (current) return <span className="inline-flex items-center gap-1 rounded-md bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700"><Loader2 className="size-3 animate-spin" />в работе</span>
  return <span className="inline-flex items-center gap-1 rounded-md bg-gray-100 px-2 py-0.5 text-[11px] text-gray-500"><Clock className="size-3" />ждёт</span>
}

function SceneCard({ scene, current, show }: { scene: Scene; current: boolean; show: (f: Frame) => void }) {
  const cols = scene.frames.length >= 4 ? 'grid-cols-4' : 'grid-cols-3'
  return (
    <div className={`flex flex-col gap-2 rounded-lg border p-3 ${current ? 'border-blue-300 bg-blue-50/30' : scene.done ? 'border-gray-200 bg-white' : 'border-dashed border-gray-200 bg-gray-50/50'}`}>
      <div className="flex items-center gap-2">
        <span className="text-sm font-semibold text-gray-900">Сцена {scene.id}</span>
        <span className="text-xs tabular-nums text-gray-400">{sec(scene.start)}–{sec(scene.end)} с</span>
        <span className="ms-auto"><Status scene={scene} current={current} /></span>
      </div>
      {scene.frames.length > 0 ? (
        <div className={`grid ${cols} gap-1.5`}>
          {scene.frames.map(f => (
            <button key={f.src + f.at} type="button" onClick={() => show(f)} title={`${f.at.replace('.', ',')} с`}
              className="group relative overflow-hidden rounded-md bg-gray-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500">
              <img src={f.url} alt={`Сцена ${scene.id}, ${f.at} с`} loading="lazy" className="block aspect-[9/16] w-full object-cover transition group-hover:opacity-90" />
              <span className="absolute bottom-1 left-1 rounded bg-black/55 px-1 text-[10px] tabular-nums text-white">{f.at.replace('.', ',')}</span>
            </button>
          ))}
        </div>
      ) : (
        <div className="flex aspect-[3/1] items-center justify-center gap-1.5 rounded-md bg-gray-100/70 text-xs text-gray-400">
          <ImageOff className="size-3.5" />{scene.done ? 'кадров нет' : 'кадров ещё нет'}
        </div>
      )}
      {scene.phrase && <p className="text-sm text-gray-900">«{scene.phrase}»</p>}
      {scene.idea && <p className="text-xs text-gray-700"><span className="text-gray-400">Идея: </span>{scene.idea}</p>}
      {scene.seen && <p className="text-xs text-gray-500 line-clamp-3" title={scene.seen}>{scene.seen}</p>}
      {scene.left && <p className="text-xs text-amber-700 line-clamp-2" title={scene.left}><span className="text-amber-500">Агент: </span>{scene.left}</p>}
    </div>
  )
}

export function StudioBoard({ slug, live }: { slug: string; live: boolean }) {
  const [open, setOpen] = useState(remembered)
  const [shown, setShown] = useState<{ scene: Scene; frame: Frame } | null>(null)
  const { data } = usePoll<Board>(`/own-broll/orders/${encodeURIComponent(slug)}/studio`, live ? (open ? 15000 : 30000) : 120000)
  if (!data?.studio) return null
  const toggle = () => setOpen(v => { try { localStorage.setItem(OPEN_KEY, v ? '0' : '1') } catch { /* private window */ } return !v })
  const scenes = data.scenes || []
  const done = data.done || 0, total = data.total || 0
  const current = WORKING.includes(data.phase || '') ? scenes.find(s => !s.done)?.id : undefined
  const critic = !data.storyboard_rounds ? (data.storyboard_ready ? 'ещё не смотрел' : '')
    : data.storyboard_passed ? `принята (круг ${data.storyboard_rounds})` : `замечания, круг ${data.storyboard_rounds}`
  const summary = !data.storyboard_ready ? `${data.phase_title} · раскадровки пока нет` : `${data.phase_title} · готово ${done} из ${total} сцен`
  return (
    <section className="mb-6 rounded-xl border border-gray-200 bg-white shadow-sm">
      <button type="button" onClick={toggle} aria-expanded={open}
        className="group flex w-full items-center gap-4 rounded-xl px-5 py-4 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-gray-300">
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-gray-900">Раскадровка и сцены</h2>
          <p className="mt-0.5 text-sm text-gray-500">{summary}</p>
          {total > 0 && (
            <div className="mt-2 h-1.5 w-full max-w-md overflow-hidden rounded-full bg-gray-100">
              <div className="h-full rounded-full bg-emerald-500 transition-all" style={{ width: `${Math.round(done / total * 100)}%` }} />
            </div>
          )}
        </div>
        <span className="inline-flex shrink-0 items-center gap-1 text-sm text-gray-500 group-hover:text-gray-900">
          {open ? 'Свернуть' : 'Показать'}<ChevronDown className={`size-4 transition-transform ${open ? 'rotate-180' : ''}`} />
        </span>
      </button>
      {open && (
        <div className="border-t border-gray-100 px-5 pb-5 pt-4">
          <div className="mb-4 flex flex-wrap gap-x-6 gap-y-1 text-xs text-gray-500">
            {critic && <span>Критик раскадровки: <span className="text-gray-900">{critic}</span></span>}
            {!!data.review_rounds && <span>Проверяющий ролика: <span className="text-gray-900">{data.review_passed ? `принял (круг ${data.review_rounds})` : `круг ${data.review_rounds}`}</span></span>}
            {scenes.length > 0 && <span>Картинки: <span className="text-gray-900">{data.rendered ? 'готовые сцены — из отрендеренного ролика, остальные — проверочные кадры агента' : 'проверочные кадры агента'}</span></span>}
          </div>
          {scenes.length === 0
            ? <p className="py-6 text-center text-sm text-gray-400">{data.phase
                ? 'Агент пишет раскадровку — сцены появятся здесь, как только она будет готова.'
                : 'Графика ещё не началась: сначала текст, голос и материалы. Сцены появятся здесь, когда агент напишет раскадровку.'}</p>
            : <div className="grid grid-cols-[repeat(auto-fill,minmax(250px,1fr))] gap-3">
                {scenes.map(s => <SceneCard key={s.id} scene={s} current={s.id === current} show={f => setShown({ scene: s, frame: f })} />)}
              </div>}
          {data.storyboard_text && (
            <details className="mt-4">
              <summary className="cursor-pointer text-sm text-gray-600 hover:text-gray-900">Полный текст раскадровки</summary>
              <pre className="mt-2 max-h-[600px] overflow-auto whitespace-pre-wrap rounded-lg bg-gray-50 p-4 font-sans text-xs text-gray-700">{data.storyboard_text}</pre>
            </details>
          )}
        </div>
      )}
      <Dialog open={!!shown} onOpenChange={v => { if (!v) setShown(null) }}>
        <DialogContent className="max-w-[min(92vw,460px)]">
          {shown && <>
            <DialogHeader>
              <DialogTitle>Сцена {shown.scene.id} · {shown.frame.at.replace('.', ',')} с</DialogTitle>
              <DialogDescription>{shown.scene.phrase ? `«${shown.scene.phrase}»` : (shown.frame.src === 'final' ? 'кадр из ролика' : 'проверочный кадр агента')}</DialogDescription>
            </DialogHeader>
            <div className="relative mx-auto aspect-[9/16] h-[min(72vh,800px)] max-w-full overflow-hidden rounded-md bg-gray-100">
              <Loader2 className="absolute top-1/2 left-1/2 size-5 -translate-x-1/2 -translate-y-1/2 animate-spin text-gray-400" />
              <img key={shown.frame.full} src={shown.frame.full} alt="" className="relative h-full w-full object-contain" />
            </div>
            <div className="flex justify-center gap-1.5">
              {shown.scene.frames.map(f => (
                <button key={f.src + f.at} type="button" onClick={() => setShown({ scene: shown.scene, frame: f })}
                  className={`rounded px-2 py-0.5 text-xs tabular-nums ${f.at === shown.frame.at ? 'bg-gray-900 text-white' : 'bg-gray-100 text-gray-600 hover:bg-gray-200'}`}>{f.at.replace('.', ',')}</button>
              ))}
            </div>
          </>}
        </DialogContent>
      </Dialog>
    </section>
  )
}
