import { ArrowUpRight, Cpu, HardDrive, Mic, Sparkles } from 'lucide-react'
import type { Limits } from '@/lib/types'
import { PageHeader, Panel } from '@/components/page'
import { StatCard } from '@/components/filter-tabs'

const oldLink = (href: string, label: string) => (
  <a href={href} className="inline-flex items-center gap-1 text-sm text-blue-600 hover:underline">
    {label}
    <ArrowUpRight className="size-3.5" />
  </a>
)

export function CostsPage({ limits }: { limits: Limits | null }) {
  const p = limits?.providers || {}
  const disk = limits?.limits?.disk
  const num = (v?: number) => (typeof v === 'number' ? Math.round(v).toLocaleString('ru-RU') : '—')
  const eleven = p.elevenlabs && p.elevenlabs.limit ? Math.round((1 - p.elevenlabs.remaining / p.elevenlabs.limit) * 100) : null

  return (
    <div className="w-full px-8 py-7 max-w-[1400px] mx-auto">
      <PageHeader
        title="Ресурсы и квоты"
        subtitle="Состояние провайдеров, воркеров и дискового пространства цеха."
        actions={oldLink('/classic#/costs', 'Журнал расходов')}
      />
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-6">
        <StatCard
          icon={Sparkles}
          label="HeyGen"
          value={p.heygen?.ok === false ? '—' : num(p.heygen?.remaining)}
          hint="кредитов осталось"
          tint="bg-violet-50 text-violet-600"
        />
        <StatCard
          icon={Mic}
          label="ElevenLabs"
          value={p.elevenlabs?.ok === false ? '—' : num(p.elevenlabs?.remaining)}
          hint={eleven == null ? 'символов осталось' : `символов · израсходовано ${eleven}%`}
          tint="bg-blue-50 text-blue-600"
        />
        <StatCard
          icon={Cpu}
          label="Воркер озвучки"
          value={p.voice_worker?.ok ? 'жив' : p.voice_worker?.ok === false ? 'молчит' : '—'}
          hint={p.voice_worker?.ok === false ? `${Math.floor(p.voice_worker.age_minutes)} мин без связи` : 'ElevenLabs bridge'}
          tint={p.voice_worker?.ok === false ? 'bg-red-50 text-red-600' : 'bg-emerald-50 text-emerald-600'}
        />
        <StatCard
          icon={HardDrive}
          label="Диск сервера"
          value={disk ? `${disk.free_gb.toFixed(0)} ГБ` : '—'}
          hint={disk ? `свободно · занято ${disk.used_percent}%` : undefined}
          tint="bg-amber-50 text-amber-600"
        />
      </div>
      <Panel title="Конфигурация провайдеров">
        <p className="text-sm text-gray-500">
          Ключи API и лимиты провайдеров (LLM, ElevenLabs, HeyGen, RunPod) задаются через переменные окружения (.env).
        </p>
      </Panel>
    </div>
  )
}
