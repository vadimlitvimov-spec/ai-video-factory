// node capture.mjs --url <https://...> --out <file.png> [options]
// node capture.mjs --github <owner/repo> --out <file.png> [options]
// node capture.mjs --github-stats <owner/repo> --out <file.png> [options]
// node capture.mjs --stargazers <owner/repo> --out <file.png> [options]
//
// v3.0 — Снимает кристально чистые 2× Retina скриншоты реальных сайтов, длинных страниц под живой скролл (--full),
// GitHub-репозиториев без README (--github), крупного блока статистики/релизов GitHub (--github-stats),
// страницы реальных разработчиков-звёзд (--stargazers) и мобильных экранов (--mobile) через Chrome Headless Shell
// по нативному Node 22 WebSocket CDP — без Playwright и внешних пакетов.
//
// Флаги:
//   --url <url>              любая веб-страница
//   --github <o/r>           GitHub dark mode: шапка + файлы + звёзды (БЕЗ баннеров и README)
//   --github-stats <o/r>     крупный чистый срез правого блока GitHub (звёзды, watching, forks, Releases) под мобильный кадр
//   --stargazers <o/r>       страница github.com/<o/r>/stargazers (живые аватарки разработчиков + счётчик звёзд)
//   --full                   длинная страница (до --max-height, по умолчанию 2800px логич. = 5600px @2x) для <LiveWebShot> скролла
//   --out <path>             куда сохранить PNG
//   --project <dir>          корень Remotion-проекта для поиска chrome-headless-shell (по умолчанию cwd)
//   --width <px>             ширина вьюпорта (по умолчанию 1080; --github: 1020; --mobile: 390)
//   --height <px>            высота вьюпорта (по умолчанию 860; --mobile: 844)
//   --max-height <px>        предел высоты для --full (по умолчанию 2800)
//   --crop-y <px>            отступ сверху при обрезке (для --github автоматически 58)
//   --crop-h <px>            высота кадра при обрезке (по умолчанию 740)
//   --scroll <px>            прокрутка по Y перед снимком (по умолчанию 0)
//   --wait <ms>              пауза после загрузки (по умолчанию 3600)
//   --light                  светлая тема (для --github-stats включена по умолчанию, если не передан --dark)
//   --dark                   принудительная тёмная тема
//   --mobile                 мобильный вьюпорт 390×844 @2x (для вставки внутрь <PhoneFrame>)
//   --hide <css>             дополнительный CSS-селектор скрываемых элементов
//   --no-clean               не прятать промо-баннеры и cookie-плашки

import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";

const args = process.argv.slice(2);
const flag = (k) => args.includes(k);
const opt = (k, d = null) => {
  const i = args.indexOf(k);
  return i >= 0 && i + 1 < args.length ? args[i + 1] : d;
};

const normRepo = (r) => r.replace(/^https?:\/\/github\.com\//, "").replace(/^\/+|\/+$/g, "");
const ghRepo = opt("--github");
const ghSiteRepo = opt("--github-site");
const ghReadmeRepo = opt("--github-readme");
const ghMediaRepo = opt("--github-media");
const ghStatsRepo = opt("--github-stats");
const ghStarsRepo = opt("--stargazers");
const sectionQuery = opt("--section", "");
const outDir = opt("--out-dir");

async function resolveGithubHomepage(repoSlug) {
  const clean = normRepo(repoSlug);
  try {
    const r = await fetch(`https://api.github.com/repos/${clean}`, { headers: { "User-Agent": "kinetic-cutout-reels" } });
    if (r.ok) {
      const d = await r.json();
      let hp = String(d.homepage || "").trim();
      if (hp && !/^https?:\/\//i.test(hp)) hp = "https://" + hp;
      if (hp && !/github\.com\//i.test(hp)) return hp;
    }
  } catch {}
  return null;
}

let rawUrl = ghRepo
  ? `https://github.com/${normRepo(ghRepo)}`
  : ghReadmeRepo
    ? `https://github.com/${normRepo(ghReadmeRepo)}`
    : ghMediaRepo
      ? `https://github.com/${normRepo(ghMediaRepo)}`
      : ghStatsRepo
        ? `https://github.com/${normRepo(ghStatsRepo)}`
        : ghStarsRepo
          ? `https://github.com/${normRepo(ghStarsRepo)}/stargazers`
          : opt("--url");
const outPath = opt("--out");

if (ghSiteRepo) {
  const siteUrl = await resolveGithubHomepage(ghSiteRepo);
  if (!siteUrl) {
    console.log(`NO_SITE: у ${ghSiteRepo} нет отдельного продуктового сайта в GitHub homepage (используй --github-media или живой интерфейс)`);
    process.exit(0);
  }
  console.log(`  github-site resolved: ${ghSiteRepo} -> ${siteUrl}`);
  rawUrl = siteUrl;
}

if (!rawUrl || (!outPath && !ghMediaRepo) || (ghMediaRepo && !outDir)) {
  console.error(
    "Использование:\n" +
      "  node capture.mjs --github-site owner/repo --full --out public/assets/real/site_full.png\n" +
      "  node capture.mjs --github-media owner/repo --out-dir public/assets/real/media\n" +
      "  node capture.mjs --github-stats owner/repo --out public/assets/real/gh_stats.png [--dark]\n" +
      "  node capture.mjs --github-readme owner/repo --out public/assets/real/readme.png [--section Usage|MCP]\n" +
      "  node capture.mjs --url https://site.com --out public/assets/real/site.png [--full] [--mobile] [--light]"
  );
  process.exit(1);
}

const isAnyGh = Boolean(ghRepo || ghReadmeRepo || ghMediaRepo || ghStatsRepo || ghStarsRepo);
const isMobile = flag("--mobile");
const isFull = flag("--full");
const isLight = flag("--dark") ? false : flag("--light") || Boolean(ghStatsRepo) || Boolean(ghStarsRepo) || Boolean(ghReadmeRepo);
const cleanBanners = !flag("--no-clean");
const projDir = path.resolve(opt("--project", process.cwd()));
const width = Number(opt("--width", isMobile ? "390" : ghReadmeRepo ? "960" : ghRepo || ghStatsRepo ? "1040" : "1080"));
const height = Number(opt("--height", isMobile ? "844" : ghStatsRepo ? "1150" : "860"));
const maxFullH = Number(opt("--max-height", ghReadmeRepo ? "1800" : "2800"));
const cropY = Number(opt("--crop-y", ghRepo || ghStarsRepo ? "58" : "0"));
const cropH = Number(opt("--crop-h", isMobile ? "844" : "740"));
const scrollY = Number(opt("--scroll", "0"));
const waitMs = Number(opt("--wait", "3600"));
const extraHide = opt("--hide", "");

function findChrome() {
  const candidates = [
    path.join(projDir, "node_modules", ".remotion", "chrome-headless-shell", "win64", "chrome-headless-shell-win64", "chrome-headless-shell.exe"),
    path.join(projDir, "node_modules", ".remotion", "chrome-headless-shell", "linux64", "chrome-headless-shell-linux64", "chrome-headless-shell"),
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    "/srv/video-factory/skill-studio/node_modules/.remotion/chrome-headless-shell/linux64/chrome-headless-shell-linux64/chrome-headless-shell",
    "/usr/bin/chromium",
    "/usr/bin/google-chrome",
  ];
  for (const c of candidates) if (fs.existsSync(c)) return c;
  const fallback = "D:\\цех1\\Проба kinetic-cutout 07.12\\node_modules\\.remotion\\chrome-headless-shell\\win64\\chrome-headless-shell-win64\\chrome-headless-shell.exe";
  if (fs.existsSync(fallback)) return fallback;
  throw new Error("Chrome / chrome-headless-shell не найден. Передайте --project <папка проекта с node_modules>");
}

class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0;
    this.pending = new Map();
    this.ready = new Promise((res, rej) => {
      this.ws.addEventListener("open", res);
      this.ws.addEventListener("error", rej);
    });
    this.ws.addEventListener("message", (ev) => {
      const m = JSON.parse(ev.data.toString());
      if (m.id && this.pending.has(m.id)) {
        const { res, rej } = this.pending.get(m.id);
        this.pending.delete(m.id);
        if (m.error) rej(new Error(m.error.message));
        else res(m.result);
      }
    });
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((res, rej) => {
      this.pending.set(id, { res, rej });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  close() { try { this.ws.close(); } catch {} }
}

const chromePath = findChrome();
const port = 9340 + Math.floor(Math.random() * 40);
const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), "kr-cdp-"));

const isHeadlessShell = path.basename(chromePath).toLowerCase().includes("headless-shell");
const proc = spawn(chromePath, [
  `--remote-debugging-port=${port}`,
  `--user-data-dir=${profileDir}`,
  ...(isHeadlessShell ? ["--headless=old"] : ["--headless=new"]),
  "--no-sandbox",
  "--disable-setuid-sandbox",
  "--disable-dev-shm-usage",
  "--disable-gpu",
  "--no-first-run",
  "--no-default-browser-check",
  "--hide-scrollbars",
  `--window-size=${width},${height}`,
  "about:blank",
], { stdio: "ignore" });

async function waitPort() {
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/json/list`);
      if (r.ok) return await r.json();
    } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error("CDP port timeout");
}

try {
  const targets = await waitPort();
  const target = targets.find((t) => t.type === "page") ?? targets[0];
  const cdp = new CDP(target.webSocketDebuggerUrl);
  await cdp.ready;
  await cdp.send("Page.enable");
  await cdp.send("Runtime.enable");
  await cdp.send("Emulation.setEmulatedMedia", {
    features: [{ name: "prefers-color-scheme", value: isLight ? "light" : "dark" }],
  });
  await cdp.send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 2,
    mobile: isMobile,
  });

  await cdp.send("Page.navigate", { url: rawUrl });
  await new Promise((r) => setTimeout(r, waitMs));

  const cleanupJs = `(() => {
    const style = document.createElement('style');
    style.textContent = '::-webkit-scrollbar{display:none!important} html,body{scrollbar-width:none!important}';
    document.head && document.head.appendChild(style);
    ${isAnyGh ? `
      document.documentElement.setAttribute('data-color-mode', '${isLight ? "light" : "dark"}');
      document.documentElement.setAttribute('data-dark-theme', 'dark');
      document.documentElement.setAttribute('data-light-theme', 'light');
      for (const s of ['.js-notice', '.flash-banner', '.signup-prompt', '.Header-old', 'header.Header']) {
        document.querySelectorAll(s).forEach(el => el.style.display = 'none');
      }
    ` : ""}
    ${cleanBanners ? `
      for (const s of ['.notification-bar', '[class*="cookie"]', '[id*="cookie"]', '[class*="announcement"]', '.js-cookie-consent-banner']) {
        document.querySelectorAll(s).forEach(el => {
          const r = el.getBoundingClientRect();
          if (r.height > 0 && r.height < 260 && (r.top < 160 || r.bottom > window.innerHeight - 200)) {
            el.style.display = 'none';
          }
        });
      }
    ` : ""}
    ${extraHide ? `document.querySelectorAll(${JSON.stringify(extraHide)}).forEach(el => el.style.display = 'none');` : ""}
    ${scrollY > 0 ? `window.scrollTo(0, ${scrollY});` : ""}
    return { scrollH: Math.max(document.body?.scrollHeight || 0, document.documentElement?.scrollHeight || 0) };
  })()`;

  const evalRes = await cdp.send("Runtime.evaluate", { expression: cleanupJs, returnByValue: true });
  await new Promise((r) => setTimeout(r, 700));

  if (ghMediaRepo) {
    // Вытаскиваем реальные демо-картинки/схемы из README репозитория (отсекаем мелкие бейджи shields.io и т.д.)
    const mediaJs = `(() => {
      const root = document.querySelector('#readme article.markdown-body') || document.querySelector('article.markdown-body') || document.body;
      const imgs = Array.from(root.querySelectorAll('img'));
      const out = [];
      for (const img of imgs) {
        const src = img.currentSrc || img.src || '';
        if (!src || /shields\\.io|badge|codecov|coveralls|travis|github\\.com\\/.*\\/workflows|star-history/i.test(src)) continue;
        const w = img.naturalWidth || Math.round(img.getBoundingClientRect().width);
        const h = img.naturalHeight || Math.round(img.getBoundingClientRect().height);
        if (w < 280 || h < 140) continue;
        if (w / Math.max(1, h) > 5.5) continue;
        if (!out.some(x => x.src === src)) out.push({ src, alt: (img.alt || '').trim(), w, h });
      }
      return out.slice(0, 4);
    })()`;
    const mRes = await cdp.send("Runtime.evaluate", { expression: mediaJs, returnByValue: true });
    const list = mRes?.result?.value || [];
    const absDir = path.resolve(outDir);
    fs.mkdirSync(absDir, { recursive: true });
    if (!list.length) {
      console.log(`NO_MEDIA: в README ${ghMediaRepo} не найдено крупных демо-картинок (используй --github-readme или --url сайта)`);
    } else {
      for (let i = 0; i < list.length; i++) {
        const item = list[i];
        try {
          const resp = await fetch(item.src);
          if (!resp.ok) continue;
          const ct = resp.headers.get("content-type") || "";
          const ext = ct.includes("jpeg") || ct.includes("jpg") ? "jpg" : ct.includes("webp") ? "webp" : ct.includes("gif") ? "gif" : "png";
          const dst = path.join(absDir, `media_${String(i + 1).padStart(2, "0")}.${ext}`);
          const ab = await resp.arrayBuffer();
          fs.writeFileSync(dst, Buffer.from(ab));
          console.log(`OK media (${item.w}x${item.h}, ${(ab.byteLength / 1024).toFixed(0)} KB, alt="${item.alt}") -> ${dst}`);
        } catch {}
      }
    }
    cdp.close();
  } else {
    let clip;
    let captureBeyondViewport = false;

    if (ghReadmeRepo) {
      // Снимаем именно живое содержимое README (примеры, код, схемы) — полностью мимо списка папок GitHub!
      const readmeRectJs = `(() => {
        const art = document.querySelector('#readme article.markdown-body') || document.querySelector('article.markdown-body');
        if (!art) return null;
        let anchorTop = art.getBoundingClientRect().top + window.scrollY;
        const q = ${JSON.stringify(sectionQuery)};
        if (q) {
          const re = new RegExp(q, 'i');
          const h = Array.from(art.querySelectorAll('h1,h2,h3,h4')).find(el => re.test((el.textContent || '').trim()));
          if (h) anchorTop = h.getBoundingClientRect().top + window.scrollY - 18;
        }
        const r = art.getBoundingClientRect();
        const artBottom = r.bottom + window.scrollY;
        const availH = Math.max(420, artBottom - anchorTop + 24);
        const wantH = Math.min(${isFull ? maxFullH : Math.min(maxFullH, 1250)}, availH);
        return {
          x: Math.max(0, Math.floor(r.left - 24)),
          y: Math.max(0, Math.floor(anchorTop - 14)),
          width: Math.min(${width}, Math.ceil(r.width + 48)),
          height: Math.ceil(wantH),
        };
      })()`;
      const rRes = await cdp.send("Runtime.evaluate", { expression: readmeRectJs, returnByValue: true });
      const rr = rRes?.result?.value;
      if (rr && rr.width > 200 && rr.height > 200) {
        clip = { x: rr.x, y: rr.y, width: rr.width, height: rr.height, scale: 1 };
        console.log(`  github-readme crop: DOM (${rr.x},${rr.y} ${rr.width}x${rr.height})`);
      } else {
        clip = { x: 0, y: 780, width, height: 1100, scale: 1 };
        console.log("  github-readme crop: fallback");
      }
      captureBeyondViewport = true;
    } else if (ghStatsRepo) {
    // Вырезаем именно правый блок статистики GitHub (звёзды, watching, forks, Releases) как в #15 Colibri
    const statsRectJs = `(() => {
      const W = ${width};
      const inRightCol = (el) => {
        const r = el.getBoundingClientRect();
        return r.width > 12 && r.height > 8 && r.left > W * 0.5 && r.top > 160;
      };
      const forkLink = Array.from(document.querySelectorAll('a[href*="/forks"]')).find(inRightCol);
      const rFork = forkLink ? forkLink.getBoundingClientRect() : null;

      const starCandidates = Array.from(document.querySelectorAll('a, div, span')).filter((el) => {
        if (!inRightCol(el)) return false;
        const txt = (el.textContent || '').replace(/\\s+/g, ' ').trim();
        if (txt.length > 36 || !/\\bstars\\b/i.test(txt)) return false;
        if (rFork && el.getBoundingClientRect().top > rFork.top) return false;
        return el.tagName === 'A' || el.children.length <= 2;
      });
      starCandidates.sort((a, b) => {
        if (a.tagName === 'A' && b.tagName !== 'A') return -1;
        if (b.tagName === 'A' && a.tagName !== 'A') return 1;
        return b.getBoundingClientRect().top - a.getBoundingClientRect().top;
      });
      const starEl = starCandidates[0] || null;
      const rStar = starEl ? starEl.getBoundingClientRect() : null;
      if (!rStar && !rFork) return null;

      const top = (rStar ? rStar.top - 10 : rFork.top - 72) + window.scrollY;
      const forkBottom = rFork ? rFork.bottom + window.scrollY : top + 120;

      const rightHeadings = Array.from(document.querySelectorAll('h2, h3'))
        .filter(inRightCol)
        .sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
      const relIdx = rightHeadings.findIndex(
        (h) => /Releases/i.test(h.textContent || '') && h.getBoundingClientRect().top > (rStar ? rStar.top : rFork.top)
      );
      const relHeading = relIdx >= 0 ? rightHeadings[relIdx] : null;
      const nextHeading = relIdx >= 0 && relIdx + 1 < rightHeadings.length ? rightHeadings[relIdx + 1] : null;

      let bottom = forkBottom + 44;
      if (relHeading) {
        const relRow = relHeading.closest('.BorderGrid-row, .BorderGrid-cell, section') || relHeading.parentElement;
        const rRel = (relRow || relHeading).getBoundingClientRect();
        bottom = rRel.bottom + window.scrollY - 6;
        if (bottom - (relHeading.getBoundingClientRect().top + window.scrollY) < 48) {
          bottom = relHeading.getBoundingClientRect().bottom + window.scrollY + 95;
        }
        if (nextHeading) {
          const nextTop = nextHeading.getBoundingClientRect().top + window.scrollY - 22;
          if (nextTop > relHeading.getBoundingClientRect().bottom + window.scrollY + 20) {
            bottom = Math.min(bottom, nextTop);
          }
        }
      }
      if (bottom - top < 180) bottom = top + 240;
      if (bottom - top > 440) bottom = top + 400;

      const colRef = relHeading || rightHeadings.find((h) => /About/i.test(h.textContent || '')) || null;
      const rCol = colRef ? colRef.getBoundingClientRect() : null;
      const colLeft = rCol && rCol.width > 160 ? rCol.left : (rStar || rFork).left;
      const colW = rCol && rCol.width > 160 ? rCol.width : 280;
      const x = Math.max(0, Math.floor(colLeft - 20));
      return {
        x,
        y: Math.max(0, Math.floor(top)),
        width: Math.min(W - x, Math.ceil(colW + 40)),
        height: Math.ceil(bottom - top),
      };
    })()`;
    const rectRes = await cdp.send("Runtime.evaluate", { expression: statsRectJs, returnByValue: true });
    const rr = rectRes?.result?.value;
    if (rr && rr.width > 120 && rr.height > 120) {
      clip = { x: rr.x, y: rr.y, width: rr.width, height: rr.height, scale: 1 };
      console.log(`  github-stats crop: DOM (${rr.x},${rr.y} ${rr.width}x${rr.height})`);
    } else {
      clip = { x: Math.round(width * 0.67), y: 260, width: Math.round(width * 0.31), height: 420, scale: 1 };
      console.log("  github-stats crop: fallback");
    }
    captureBeyondViewport = true;
  } else if (isFull) {
    const fullH = Math.max(height, Math.min(maxFullH, (evalRes?.result?.value?.scrollH || height) - cropY));
    clip = { x: 0, y: cropY, width, height: fullH, scale: 1 };
    captureBeyondViewport = true;
  } else {
    const clipH = Math.min(cropH, height - cropY);
    clip = { x: 0, y: cropY, width, height: clipH, scale: 1 };
  }

  const { data } = await cdp.send("Page.captureScreenshot", {
    format: "png",
    clip,
    captureBeyondViewport,
  });

  const absOut = path.resolve(outPath);
  fs.mkdirSync(path.dirname(absOut), { recursive: true });
    const buf = Buffer.from(data, "base64");
    fs.writeFileSync(absOut, buf);
    console.log(`OK 2x screenshot (${Math.round(clip.width * 2)}x${Math.round(clip.height * 2)}, ${(buf.length / 1024).toFixed(0)} KB) -> ${absOut}`);
    cdp.close();
  }
} finally {
  proc.kill();
  try { fs.rmSync(profileDir, { recursive: true, force: true }); } catch {}
}
