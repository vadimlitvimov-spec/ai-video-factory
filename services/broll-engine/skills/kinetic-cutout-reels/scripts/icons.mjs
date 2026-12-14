// node icons.mjs <projectDir> <slug1> [slug2 ...]
// Скачивает официальные векторные логотипы с Simple Icons CDN (https://cdn.simpleicons.org/<slug>)
// и пересобирает/дополняет <projectDir>/src/lib/BrandIcons.tsx (inline SVG — 100% резкость на 1080p, без сети на рендере).
//
// Пример: node icons.mjs ./my-reel claude anthropic github supabase vercel railway openai cursor docker

import fs from "node:fs";
import path from "node:path";

const [projArg, ...slugs] = process.argv.slice(2);
if (!projArg || !slugs.length) {
  console.error("Использование: node icons.mjs <папка_проекта> <slug1> [slug2 ...]");
  process.exit(1);
}

const proj = path.resolve(projArg);
const outFile = path.join(proj, "src", "lib", "BrandIcons.tsx");
fs.mkdirSync(path.dirname(outFile), { recursive: true });

// Сохранить существующие пути из BrandIcons.tsx (чтобы дополнять, а не стирать)
const paths = {};
if (fs.existsSync(outFile)) {
  const src = fs.readFileSync(outFile, "utf8");
  for (const m of src.matchAll(/^\s*([a-zA-Z0-9_]+):\s*"([^"]+)",?\s*$/gm)) {
    paths[m[1]] = m[2];
  }
}

// Встроенный официальный 4-плиточный Windows (в Simple Icons убран по политике бренда)
if (!paths.windows) {
  paths.windows = "M2 3.5h9.2v8.2H2V3.5zm10.8 0H22v8.2h-9.2V3.5zM2 12.8h9.2V21H2v-8.2zm10.8 0H22V21h-9.2v-8.2z";
}

let added = 0;
for (const raw of slugs) {
  const slug = raw.toLowerCase().trim();
  const key = slug.replace(/[^a-z0-9]/g, "");
  if (key === "windows") continue;
  try {
    const r = await fetch(`https://cdn.simpleicons.org/${encodeURIComponent(slug)}`);
    if (!r.ok) {
      console.warn(`  ✗ ${slug}: HTTP ${r.status}`);
      continue;
    }
    const svg = await r.text();
    const m = svg.match(/d="([^"]+)"/);
    if (!m) {
      console.warn(`  ✗ ${slug}: не найден <path d=...>`);
      continue;
    }
    paths[key] = m[1];
    added++;
    console.log(`  ✓ ${key} (${slug})`);
  } catch (e) {
    console.warn(`  ✗ ${slug}: ${e.message}`);
  }
}

const keys = Object.keys(paths).sort();
const ts = [
  'import React from "react";',
  "",
  "export const BRAND_PATHS = {",
  ...keys.map((k) => `  ${k}: "${paths[k]}",`),
  "} as const;",
  "",
  "export type BrandName = keyof typeof BRAND_PATHS;",
  "",
  'export const BrandIcon: React.FC<{ name: BrandName; size?: number; color?: string; style?: React.CSSProperties }> = ({ name, size = 36, color = "currentColor", style }) => (',
  '  <svg viewBox="0 0 24 24" width={size} height={size} fill={color} style={{ display: "block", flexShrink: 0, ...style }}>',
  "    <path d={BRAND_PATHS[name]} />",
  "  </svg>",
  ");",
  "",
].join("\n");

fs.writeFileSync(outFile, ts, "utf8");
console.log(`Готово: +${added} новых, всего ${keys.length} иконок -> ${outFile}`);
