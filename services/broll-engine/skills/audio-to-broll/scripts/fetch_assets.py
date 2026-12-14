"""Скачивает настоящие значки и картинки для ролика.

    python fetch_assets.py <slug> <спецификация> [<спецификация> ...]

Спецификации:
    si:<имя>              значок бренда из Simple Icons (adobephotoshop, microsoftexcel, figma, notion…)
                          → дописывается в videos/<slug>/kit/brands.ts, рисуется компонентом <Brand id=…/>
    gh:<владелец>/<репо>  иконка приложения из репозитория (папки app-icon, icons, logo; берётся самая крупная)
                          → public/assets/<репо>.png; если иконки нет, берётся аватар владельца
    avatar:<владелец>     аватар пользователя или организации GitHub → public/assets/<владелец>.png
    url:<имя>=<адрес>     любая картинка по прямой ссылке → public/assets/<имя>
    shot:<имя>=<адрес>    то же, для скриншотов (README, сайт продукта, launcher-assets)

Список Simple Icons: https://simpleicons.org (имя = slug в адресе значка).
Скачанное — данные, а не код: только картинки, ничего не запускается.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")

STUDIO = os.environ.get("BROLL_STUDIO") or ("/srv/video-factory/skill-studio" if os.path.isdir("/srv/video-factory/skill-studio") else None) or os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Temp", "broll-studio")
# Свежая версия и 12.0.0: из новых версий по просьбе брендов убраны Adobe и Microsoft.
SI_VERSIONS = ["16.36.0", "12.0.0"]
SI = "https://cdn.jsdelivr.net/npm/simple-icons@"
UA = {"User-Agent": "audio-to-broll"}


def get(url, binary=True):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return data if binary else data.decode("utf-8")


def save(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    print(f"  сохранено {os.path.relpath(path, STUDIO)} ({len(data) // 1024} КБ)")


_si_meta = {}


def si_meta(ver):
    if ver not in _si_meta:
        _si_meta[ver] = {}
        for rel in ("data/simple-icons.json", "_data/simple-icons.json"):
            try:
                items = json.loads(get(f"{SI}{ver}/{rel}", binary=False))
            except Exception:
                continue
            items = items.get("icons", items) if isinstance(items, dict) else items
            for item in items:
                slug = item.get("slug") or re.sub(r"[^a-z0-9]", "", item["title"].lower().replace("+", "plus").replace(".", "dot").replace("&", "and"))
                _si_meta[ver][slug] = item
            break
    return _si_meta[ver]


def add_brand(video, slug):
    svg, ver = None, None
    for v in SI_VERSIONS:
        try:
            svg, ver = get(f"{SI}{v}/icons/{slug}.svg", binary=False), v
            break
        except Exception:
            continue
    if svg is None:
        raise RuntimeError("такого значка нет в Simple Icons")
    m = re.search(r'<path d="([^"]+)"', svg)
    title = re.search(r"<title>(.*?)</title>", svg)
    if not m:
        raise RuntimeError("в значке нет пути")
    meta = {}
    try:
        meta = si_meta(ver).get(slug, {})
    except Exception:
        pass
    entry = {"title": title.group(1) if title else slug, "hex": "#" + meta.get("hex", "17181C"), "path": m.group(1)}
    f = os.path.join(video, "kit", "brands.ts")
    data = {}
    if os.path.exists(f):
        txt = open(f, encoding="utf-8").read()
        j = re.search(r"BRANDS: Record<string, BrandData> = (\{.*\});", txt, re.S)
        if j:
            data = json.loads(j.group(1))
    data[slug] = entry
    body = json.dumps(data, ensure_ascii=False, indent=1)
    with open(f, "w", encoding="utf-8") as out:
        out.write("// Создаётся scripts/fetch_assets.py (значки Simple Icons, CC0). Руками не правь.\n")
        out.write("export type BrandData = {title: string; hex: string; path: string};\n")
        out.write(f"export const BRANDS: Record<string, BrandData> = {body};\n")
    print(f"  значок {slug}: {entry['title']} {entry['hex']}")


def gh_icon(video, repo):
    owner, name = repo.split("/", 1)
    tree = json.loads(get(f"https://api.github.com/repos/{owner}/{name}/git/trees/HEAD?recursive=1", binary=False))
    best = None
    for t in tree.get("tree", []):
        p = t["path"].lower()
        if t["type"] != "blob" or not p.endswith((".png", ".svg")):
            continue
        if not any(w in p for w in ("app-icon", "appicon", "icon", "logo")):
            continue
        if any(w in p for w in ("node_modules", "test", "fixture", "favicon-16", "16x16", "24x24", "32x32")):
            continue
        size = t.get("size", 0) or 0
        m = re.search(r"(\d{2,4})x\1", p)
        score = (int(m.group(1)) if m else 0) * 10_000 + size
        if best is None or score > best[0]:
            best = (score, t["path"])
    out = os.path.join(video, "public", "assets", f"{name}.png")
    if best:
        ext = os.path.splitext(best[1])[1]
        out = os.path.join(video, "public", "assets", f"{name}{ext}")
        save(out, get(f"https://raw.githubusercontent.com/{owner}/{name}/HEAD/{best[1]}"))
        print(f"  из {best[1]}")
    else:
        print("  иконки в репозитории нет, беру аватар владельца")
        save(out, get(f"https://github.com/{owner}.png?size=512"))


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    slug = sys.argv[1]
    video = os.path.join(STUDIO, "videos", slug)
    if not os.path.isdir(video):
        sys.exit(f"нет папки ролика {video}: сначала new_video.sh")
    # разбор эталона идёт раньше фактов и значков
    if subprocess.call([sys.executable, "-I", os.path.join(os.path.dirname(os.path.abspath(__file__)), "etalon.py"), "check", slug]):
        sys.exit(1)
    bad = 0
    for spec in sys.argv[2:]:
        kind, _, rest = spec.partition(":")
        print(spec)
        try:
            if kind == "si":
                add_brand(video, rest)
            elif kind == "gh":
                gh_icon(video, rest)
            elif kind == "avatar":
                save(os.path.join(video, "public", "assets", f"{rest}.png"), get(f"https://github.com/{rest}.png?size=512"))
            elif kind in ("url", "shot"):
                name, _, url = rest.partition("=")
                save(os.path.join(video, "public", "assets", name), get(url))
            else:
                raise RuntimeError("неизвестный вид")
        except Exception as e:
            bad += 1
            print(f"  НЕ ВЫШЛО: {e}")
    if bad:
        print(f"\nНе скачано: {bad}. Найди другой источник, не рисуй значок по памяти.")


if __name__ == "__main__":
    main()
