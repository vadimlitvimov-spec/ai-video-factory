"""Offline 4:5 carousel using the same storyboard and visual language as local video."""
import json
from itertools import chain
from math import ceil, pi, sin
from pathlib import Path
import subprocess
import tempfile

from PIL import Image, ImageDraw

from .local_render import DEMO_TITLE, MAX_TITLE, WIDTH, _encode, plan
from .local_render.artwork import PALETTES, _font, _illustration, _petals, _wrap


HEIGHT = 1350
FPS = 24
SECONDS = 3
MAX_CARDS = 10


def _cards(spec):
    parts = plan(spec.get("narration", ""), spec.get("scenes"))
    title = " ".join((spec.get("title") or "").split()) or DEMO_TITLE
    if len(title) > MAX_TITLE:
        raise ValueError(f"Сократите заголовок до {MAX_TITLE} знаков.")
    if parts[0][0] == title and len(parts) > 1:
        parts.pop(0)
    # Merge adjacent phrases first, preserving the full narration.
    while len(parts) >= MAX_CARDS:
        i = min(range(len(parts) - 1), key=lambda k: len(parts[k][0]) + len(parts[k+1][0]))
        parts[i:i+2] = [(parts[i][0] + " " + parts[i+1][0], parts[i][1])]
    return [(title, "play"), *parts]


def _layout(text):
    for size in range(108, 25, -2):
        lines = _wrap(text, size, 896)
        if lines and len(lines) * size * 1.17 <= 560:
            return _font(size), lines
    raise ValueError("Разбейте длинное слово на слайде на части.")


def _animate(text, motif, index, total):
    palette = PALETTES[index % len(PALETTES)]
    bg, ink, accent, _, _ = palette
    card = Image.new("RGB", (WIDTH, HEIGHT), bg)
    d = ImageDraw.Draw(card)
    _petals(d, 119, 108, 36, 0.3, (accent, bg), 12)
    d.line((193, 108, 788, 108), ink, 3)
    d.text((990, 108), f"{index+1:02d} / {total:02d}", ink, _font(34), anchor="rm")
    face, lines = _layout(text)
    for i, line in enumerate(lines):
        y = round(1000 + (i-(len(lines)-1)/2) * face.size * 1.17)
        d.text((540, y), line, accent if i == len(lines)-1 else ink, face, anchor="mm")
    count = SECONDS * FPS
    for frame in range(count):
        phase = frame / count
        sprite = _illustration(motif, palette, frame/FPS, phase, 0.5 + 0.35*sin(phase*6*pi))
        image = card.copy()
        image.paste(sprite.resize((568, 565), Image.Resampling.BILINEAR), (256, 150))
        yield image


def render_slides(d: Path, spec: dict) -> Path:
    cards = _cards(spec)
    slides, clips = [], []
    columns = min(3, len(cards))
    sheet = Image.new("RGB", (columns * 288, ceil(len(cards) / columns) * 360), "#E5E5E5")
    d = Path(d).resolve()
    d.mkdir(exist_ok=True, parents=True)
    out = d / "out"
    with tempfile.TemporaryDirectory(dir=d, prefix=".carousel-") as temp:
        stage = Path(temp)
        for i, (text, motif) in enumerate(cards):
            stem = f"slide-{i+1:02d}"
            slides.append({"type": "cover" if i == 0 else "text", "lines": [{"t": text}]})
            frames = _animate(text, motif, i, len(cards))
            first = next(frames)
            first.save(stage / (stem + ".png"))
            sheet.paste(first.resize((288, 360), Image.Resampling.LANCZOS),
                        (i % columns * 288, i // columns * 360))
            clip = stem + ".mp4"
            clips.append("file " + clip)
            _encode(stage / clip, None, chain([first], frames), height=HEIGHT, fps=FPS)
        (stage / "clips.txt").write_text("\n".join(clips) + "\n", encoding="ascii")
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "concat", "-safe", "1",
                        "-i", "clips.txt", "-c", "copy", "-movflags", "+faststart", "preview-all.mp4"],
                       check=True, timeout=30, cwd=stage, stderr=subprocess.PIPE)
        sheet.save(stage / "all-slides.jpg", quality=92)
        caption = spec.get("narration") or " ".join(text for text, _ in cards[1:])
        (stage / "caption.md").write_text(caption, encoding="utf-8")
        (stage / "slides.json").write_text(json.dumps({"slides": slides}, ensure_ascii=False), encoding="utf-8")
        (stage / "caption-copy.md").write_text(caption, encoding="utf-8")
        out.mkdir(exist_ok=True)
        (stage / "caption-copy.md").replace(d / "caption.md")
        (stage / "slides.json").replace(d / "slides.json")
        for path in stage.glob("*"):
            if path.name != "clips.txt":
                path.replace(out / path.name)
    return out
