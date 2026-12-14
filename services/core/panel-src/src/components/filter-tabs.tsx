export function FilterTabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string; count?: number }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex rounded-lg bg-gray-100 p-1">
      {tabs.map(t => (
        <button key={t.id} type="button" onClick={() => onChange(t.id)}
          className={`px-3 py-1.5 text-sm rounded-md transition ${value === t.id ? 'bg-white text-gray-900 shadow-sm font-medium' : 'text-gray-500 hover:text-gray-800'}`}>
          {t.label}{t.count != null && <span className="ms-1.5 text-xs text-gray-400 tabular-nums">{t.count}</span>}
        </button>
      ))}
    </div>
  )
}

export function StatCard({ icon: Icon, label, value, hint, tint }: { icon: any; label: string; value: string | number; hint?: string; tint: string }) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 shadow-sm">
      <div className={`inline-flex rounded-lg p-2 ${tint}`}><Icon className="size-4" /></div>
      <p className="mt-3 text-sm text-gray-500">{label}</p>
      <p className="text-2xl font-semibold text-gray-900 tabular-nums">{value}</p>
      {hint && <p className="text-xs text-gray-400 mt-0.5">{hint}</p>}
    </div>
  )
}
