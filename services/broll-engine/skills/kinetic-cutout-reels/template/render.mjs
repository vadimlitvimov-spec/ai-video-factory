// node render.mjs <CompositionId> [ещё id...] [--out dir]  — бандл один раз, рендер в out/<id>.mp4
import { bundle } from "@remotion/bundler";
import { renderMedia, selectComposition } from "@remotion/renderer";
import path from "node:path";
import fs from "node:fs";
const args = process.argv.slice(2);
const oi = args.indexOf("--out");
const out = path.resolve(oi >= 0 ? args[oi + 1] : "out");
const ids = args.filter((a, i) => oi < 0 || (i !== oi && i !== oi + 1));
const port = Number(process.env.REMOTION_PORT || (3400 + Math.floor(Math.random() * 500)));
const concurrency = Number(process.env.REMOTION_CONCURRENCY || (process.platform === "linux" ? 2 : 4));
fs.mkdirSync(out, { recursive: true });
const serveUrl = await bundle({ entryPoint: path.resolve("src/index.ts"), publicDir: path.resolve("public") });
for (const id of ids) {
  const t0 = Date.now();
  const composition = await selectComposition({ serveUrl, id, port });
  await renderMedia({ port, composition, serveUrl, codec: "h264", outputLocation: path.join(out, `${id}.mp4`), crf: 18, concurrency, imageFormat: "jpeg", jpegQuality: 92, logLevel: "error" });
  console.log(id, "ok", ((Date.now() - t0) / 1000).toFixed(1) + "s", "->", path.join(out, `${id}.mp4`));
}
