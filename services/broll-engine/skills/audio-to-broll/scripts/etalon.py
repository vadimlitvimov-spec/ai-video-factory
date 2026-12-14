"""Разбор эталона: обязательный шаг перед раскадровкой.

    python etalon.py init <slug>    создаёт videos/<slug>/разбор-эталона.md со строкой на каждый лист
    python etalon.py check <slug>   код 0, если разбор заполнен; иначе объясняет, что осталось

fetch_assets.py, stills.sh и render.sh зовут check и не работают, пока разбор пуст.
Причина: чаты со скиллом смотрели 0, 0 и 5 листов из 44, а чат, чьи ролики владелец принял,
посмотрел все 44 до первой сцены.
Ролики без этого файла (сделанные раньше) проверка пропускает.

Заодно проверяет раскадровку: ссылка на образец значит, что сцену скопировали, а не придумали.
"""
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ETALON = os.path.join(SKILL, "references", "etalon")
REELS = [
    ("1-everything-claude-code", "Everything Claude Code, 75 с"),
    ("2-trader", "Трейдер, 47 с"),
    ("3-decompile", "Декомпиляция, 119 с"),
]
NAME = "разбор-эталона.md"
HOW = "## Как работает автор"
TAKE = "## Что беру в этот ролик"
HOW_HINT = "Своими словами: как устроены окна и настоящий интерфейс, как строится сцена, чем сцены сменяются, что и как делает краб, как показан инструмент, откуда берётся ощущение скорости."
TAKE_HINT = "Какие ходы автора подходят к этой озвучке и к каким фразам. Сцены придумывай от слов, а не копируй."
MIN_ENTRY = 40
MIN_HOW = 300
MIN_TAKE = 150
OPENING_V2_FROM = '2026-12-05T18:50:00+00:00'
WINDOW_MIN_START = 10.0


def studio():
    if os.environ.get("BROLL_STUDIO"):
        return os.environ["BROLL_STUDIO"]
    if os.path.isdir("/srv/video-factory/skill-studio"):
        return "/srv/video-factory/skill-studio"
    if os.environ.get("LOCALAPPDATA"):
        return os.path.join(os.environ["LOCALAPPDATA"], "Temp", "broll-studio")
    return os.path.join(os.path.expanduser("~"), ".cache", "broll-studio")


def path_for(slug):
    return os.path.join(studio(), "videos", slug, NAME)


def sheets():
    for folder, title in REELS:
        d = os.path.join(ETALON, folder)
        files = [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith(".jpg")] if os.path.isdir(d) else []
        yield title, files


def init(slug):
    p = path_for(slug)
    if os.path.exists(p):
        return 0
    total = sum(len(files) for _, files in sheets())
    out = [
        "# Разбор эталона",
        "",
        f"Открой через Read все {total} листов по порядку, глазами, ни одного не пропуская. Это раскадровки трёх роликов автора, на которого владелец равняется.",
        "После каждого листа заполни строку «Вижу» своими словами: что в кадре, что меняется, чем сменяется сцена. Пиши про этот лист, а не общие слова.",
        "В конце заполни два раздела. Пока файл пуст, fetch_assets, stills и render не запустятся.",
        "",
    ]
    for title, files in sheets():
        out += [f"## {title}", ""]
        for f in files:
            out += [f"`{f}`", "Вижу: ", ""]
    out += [HOW, "", HOW_HINT, "", "", TAKE, "", TAKE_HINT, "", ""]
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(out))
    print(f"разбор эталона: {p} ({total} листов)")
    return 0


def _is_opening_v2(vdir, slug):
    if os.path.exists(os.path.join(vdir, ".opening_v2")):
        return True
    jobs_root = os.environ.get("BROLL_JOBS_DIR") or "/srv/video-factory/projects/own-broll-mode/jobs"
    jp = os.path.join(jobs_root, slug, "job.json")
    if os.path.isfile(jp):
        try:
            import json
            with open(jp, encoding="utf-8") as fh:
                return str(json.load(fh).get("created_at") or "") >= OPENING_V2_FROM
        except (OSError, ValueError):
            pass
    return False


def _early_window_rows(lines):
    bad = []
    in_check = False
    for ln in lines:
        s = ln.strip()
        if s.startswith("## Проверка ролика"):
            in_check = True
            continue
        if not in_check or not s.startswith("|") or "---" in s:
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) < 3:
            continue
        is_win = any(re.fullmatch(r"\*{0,2}окно\*{0,2}(?:\s*#\d+)?", c.lower()) for c in cells[1:])
        if not is_win:
            continue
        for c in cells[1:]:
            m = re.search(r"(\d+(?:[.,]\d+)?)\s*[–—-]\s*(\d+(?:[.,]\d+)?)", c)
            if m:
                start = float(m.group(1).replace(",", "."))
                if start < WINDOW_MIN_START:
                    bad.append(f"{cells[0]}: {start:.2f} с")
                break
    return bad


def section(text, start, hint, end=None):
    i = text.find(start)
    if i < 0:
        return ""
    body = text[i + len(start):]
    if end and end in body:
        body = body[: body.index(end)]
    return body.replace(hint, "").strip()


def check(slug):
    p = path_for(slug)
    if not os.path.exists(p):
        return 0
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    total = sum(len(files) for _, files in sheets())
    entries = [e.strip() for e in re.findall(r"^Вижу:(.*)$", text, re.M)]
    filled = [e for e in entries if len(e) >= MIN_ENTRY]
    problems = []
    if len(filled) < total:
        problems.append(f"заполнено листов: {len(filled)} из {total} (строка «Вижу», от {MIN_ENTRY} знаков)")
    if len(set(filled)) < len(filled):
        problems.append("есть одинаковые строки: каждый лист описывается отдельно")
    if len(section(text, HOW, HOW_HINT, TAKE)) < MIN_HOW:
        problems.append(f"раздел «{HOW[3:]}» пуст или короче {MIN_HOW} знаков")
    if len(section(text, TAKE, TAKE_HINT)) < MIN_TAKE:
        problems.append(f"раздел «{TAKE[3:]}» пуст или короче {MIN_TAKE} знаков")
    vdir = os.path.dirname(p)
    story = os.path.join(vdir, "раскадровка.md")
    if os.path.exists(story):
        with open(story, encoding="utf-8") as fh:
            story_lines = fh.readlines()
        hits = [ln.strip()[:70] for ln in story_lines if re.search(r"образ[её]?ц|example-|как в прошл", ln, re.I)]
        if hits:
            problems.append("раскадровка ссылается на образец или прошлый ролик, сцены надо придумать от слов: " + hits[0])
        if _is_opening_v2(vdir, slug):
            early_win = _early_window_rows(story_lines)
            if early_win:
                problems.append(f"в раскадровке окно начинается до {WINDOW_MIN_START:g} с ({early_win[0]}): первые 10 секунд — только мультик-истории без окон")
    if problems:
        print("СТОП: нельзя идти дальше. Разбор эталона (открой листы через Read и заполни файл):", file=sys.stderr)
        print(f"  {p}", file=sys.stderr)
        for x in problems:
            print(f"  - {x}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("init", "check"):
        print(__doc__)
        sys.exit(2)
    sys.exit(init(sys.argv[2]) if sys.argv[1] == "init" else check(sys.argv[2]))
