// node sticker.mjs <input.(png|jpg)> <output.png> [--outline 18] [--circle] [--bw] [--size 480] [--keep-bg]
// Делает тактильный белый вырубной стикер (как в топ-10 @InsiderForce и наших крабах Clawd):
//   - для прозрачного PNG (краб, 3D-иконка): наращивает ровный белый виниловый контур --outline px;
//   - для непрозрачного студийного рендера на белом фоне (из image-generator): автоматически вырезает
//     связанный внешний белый фон (BFS flood-fill от краёв, сохраняя белые блики внутри предмета!)
//     и затем наращивает чистый белый виниловый контур --outline px;
//   - с --circle: вырезает круглый медальон с толстой белой рамкой (--bw добавляет журнальный ч/б контраст).
// Требует Python 3 + Pillow (работает и на Windows, и в Linux/WSL).

import { execFileSync } from "node:child_process";
import path from "node:path";

const args = process.argv.slice(2);
const flag = (k) => args.includes(k);
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const pos = args.filter((a, i) => !a.startsWith("--") && !(i > 0 && ["--outline", "--size"].includes(args[i - 1])));

if (pos.length < 2) {
  console.error("Использование: node sticker.mjs <in.png|jpg> <out.png> [--outline 18] [--circle] [--bw] [--size 480]");
  process.exit(1);
}

const inp = path.resolve(pos[0]);
const out = path.resolve(pos[1]);
const outline = Number(opt("--outline", "18"));
const size = Number(opt("--size", "480"));
const isCircle = flag("--circle");
const isBw = flag("--bw");
const keepBg = flag("--keep-bg");
const pyBin = process.platform === "win32" ? "python" : "python3";

const py = `
from collections import deque
from pathlib import Path
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

inp = Path(${JSON.stringify(inp)})
out = Path(${JSON.stringify(out)})
out.parent.mkdir(parents=True, exist_ok=True)
border_px = ${outline}
sz = ${size}
is_circle = ${isCircle ? "True" : "False"}
is_bw = ${isBw ? "True" : "False"}
keep_bg = ${keepBg ? "True" : "False"}

def strip_outer_white_bg(img_rgba):
    w, h = img_rgba.size
    px = img_rgba.load()
    # Проверяем углы: если по краям уже прозрачно — фон уже удалён
    corners = [px[0, 0], px[w - 1, 0], px[0, h - 1], px[w - 1, h - 1]]
    if sum(1 for c in corners if c[3] < 40) >= 2:
        return img_rgba
    # Берём эталонный цвет фона из углов (должен быть светлым/белым)
    avg_r = sum(c[0] for c in corners) / 4.0
    avg_g = sum(c[1] for c in corners) / 4.0
    avg_b = sum(c[2] for c in corners) / 4.0
    if min(avg_r, avg_g, avg_b) < 200:
        return img_rgba

    visited = bytearray(w * h)
    q = deque()
    def is_bg(r, g, b):
        # Светлый фон с малым отклонением от эталона углов и низкой насыщенностью
        if min(r, g, b) < 218:
            return False
        spread = max(r, g, b) - min(r, g, b)
        diff = abs(r - avg_r) + abs(g - avg_g) + abs(b - avg_b)
        return spread <= 24 and diff <= 75

    for x in range(w):
        for y in (0, h - 1):
            r, g, b, a = px[x, y]
            if is_bg(r, g, b):
                idx = y * w + x
                if not visited[idx]:
                    visited[idx] = 1
                    q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            r, g, b, a = px[x, y]
            if is_bg(r, g, b):
                idx = y * w + x
                if not visited[idx]:
                    visited[idx] = 1
                    q.append((x, y))

    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                idx = ny * w + nx
                if not visited[idx]:
                    r, g, b, a = px[nx, ny]
                    if is_bg(r, g, b):
                        visited[idx] = 1
                        q.append((nx, ny))

    # Применяем прозрачность к найденному внешнему фону + мягко чистим 1px кромку
    alpha = Image.new("L", (w, h), 255)
    apx = alpha.load()
    for y in range(h):
        row_off = y * w
        for x in range(w):
            if visited[row_off + x]:
                apx[x, y] = 0
    # Лёгкое сужение маски на 1 px против светлого ореола + сглаживание
    alpha = alpha.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
    res = img_rgba.copy()
    res.putalpha(alpha)
    bbox = res.getbbox()
    if bbox:
        res = res.crop(bbox)
    # Если предмет огромный (>900px) — аккуратно ужимаем до 900px по длинной стороне, чтобы обводка --outline была пропорциональна
    mw = max(res.size)
    if mw > 900:
        scale = 900.0 / mw
        res = res.resize((max(1, int(res.width * scale)), max(1, int(res.height * scale))), Image.Resampling.LANCZOS)
    return res

if is_circle:
    im = Image.open(inp).convert("RGB")
    if is_bw:
        g = ImageOps.grayscale(im)
        g = ImageEnhance.Contrast(g).enhance(1.22)
        g = ImageEnhance.Sharpness(g).enhance(1.3)
        im = ImageOps.colorize(g, black="#18181A", white="#F6F3EE").convert("RGBA")
    else:
        im = im.convert("RGBA")
    pad = max(14, border_px)
    inner = ImageOps.fit(im, (sz - pad * 2, sz - pad * 2), method=Image.Resampling.LANCZOS, centering=(0.5, 0.38))
    canvas = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    m_out = Image.new("L", (sz, sz), 0)
    ImageDraw.Draw(m_out).ellipse((3, 3, sz - 4, sz - 4), fill=255)
    wbg = Image.new("RGBA", (sz, sz), (255, 255, 255, 255))
    wbg.putalpha(m_out)
    canvas = Image.alpha_composite(canvas, wbg)
    m_in = Image.new("L", inner.size, 0)
    ImageDraw.Draw(m_in).ellipse((0, 0, inner.width - 1, inner.height - 1), fill=255)
    inner.putalpha(m_in)
    canvas.paste(inner, (pad, pad), inner)
    canvas.save(out, "PNG", optimize=True)
    print(f"OK circle sticker {canvas.size} -> {out}")
else:
    im = Image.open(inp).convert("RGBA")
    if not keep_bg:
        im = strip_outer_white_bg(im)
    if is_bw:
        a = im.split()[3]
        g = ImageEnhance.Contrast(ImageOps.grayscale(im)).enhance(1.2)
        im = ImageOps.colorize(g, black="#18181A", white="#F6F3EE").convert("RGBA")
        im.putalpha(a)
    pad = border_px + 12
    w, h = im.size
    canvas = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    canvas.paste(im, (pad, pad), im)
    dilated = canvas.split()[3]
    for _ in range(max(1, border_px // 3)):
        dilated = dilated.filter(ImageFilter.MaxFilter(7))
    dilated = dilated.filter(ImageFilter.GaussianBlur(1.4))
    w_alpha = dilated.point(lambda a: 255 if a > 80 else int(a * 3))
    backing = Image.new("RGBA", canvas.size, (255, 255, 255, 255))
    backing.putalpha(w_alpha)
    res = Image.alpha_composite(backing, canvas)
    bbox = res.getbbox()
    if bbox:
        x0, y0, x1, y1 = bbox
        res = res.crop((max(0, x0 - 4), max(0, y0 - 4), min(res.width, x1 + 4), min(res.height, y1 + 4)))
    res.save(out, "PNG", optimize=True)
    print(f"OK die-cut sticker {res.size} -> {out}")
`;

execFileSync(pyBin, ["-c", py], { stdio: "inherit" });
