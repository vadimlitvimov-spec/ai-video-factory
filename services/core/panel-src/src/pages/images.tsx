// Owner 2026-10-19: «Генерация изображений» is a separate section the owner builds with GPT. The panel only frames
// its own page (/images/ from /opt/video-factory-images/web, API /api/images/* → its own service) — nothing here
// reads or changes the other sections. Rules for the section: /opt/video-factory-images/AGENTS.md.
export function ImagesPage() {
  return <iframe src="/images/" title="Генерация изображений" className="block h-[calc(100vh-3.5rem)] w-full border-0" />
}
