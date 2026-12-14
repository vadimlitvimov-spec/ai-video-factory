#!/usr/bin/env python3
"""Install the two optional Remotion workspaces without replacing existing work."""
import argparse
import math
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
ENGINE = REPO / "services/broll-engine"
TEMPLATES = {
    "skill-studio": ENGINE / "skills/audio-to-broll/assets/template",
    "kinetic-studio": ENGINE / "skills/kinetic-cutout-reels/template",
}
SOUNDS = {
    "whoosh-short": "whoosh swipe scan slide fan",
    "click": "click tick shutter snap press",
    "typing": "type pen paper",
    "key-press": "key clack",
    "impact-bass-1": "impact thud",
    "pop": "pop confirm",
    "glitch-1": "buzz",
}


def sounds(root):
    """Reuse the public FFmpeg synthesizer. Nothing is read from private sound libraries."""
    synth = runpy.run_path(str(REPO / "scripts/generate-demo-audio.py"))
    for source, names in SOUNDS.items():
        first, *rest = names.split()
        path = root / "sfx" / (first + ".wav")
        synth["synth_audio"](path, *synth["SFX_FILTERS"][source])
        for name in rest:
            shutil.copyfile(path, root / "sfx" / (name + ".wav"))
    synth["synth_audio"](
        root / "audio/track-1111.mp3",
        "aevalsrc=0.07*sin(2*PI*110*t)*(0.6+0.4*sin(2*PI*2*t))+0.04*sin(2*PI*165*t):s=48000:d=90",
        "lowpass=f=900,afade=t=in:d=0.5,afade=t=out:st=88:d=2",
    )


def stickers(root):
    # The Kinetic template uses this path for its corner ornament. Draw an abstract rosette.
    folder = root / "assets/stickers"
    folder.mkdir(parents=True)
    im = Image.new("RGBA", (512, 512))
    draw = ImageDraw.Draw(im)
    for i in range(12):
        t = i * math.tau / 12
        cx, cy = 256 + 162 * math.cos(t), 256 + 162 * math.sin(t)
        draw.ellipse((cx-72, cy-72, cx+72, cy+72), "#D97757")
    draw.ellipse((101, 101, 411, 411), "#D97757")
    draw.ellipse((197, 197, 315, 315), (0, 0, 0, 0))
    im.save(folder / "claude_star3d.png")


def costumes(folder):
    """Original pixel-art stickers for the six switchable costumes in ExampleMods."""
    folder.mkdir(exist_ok=True)
    dark, orange, gold = "#192535", "#E66339", "#FFD852"
    for name in ("astronaut", "pirate", "cowboy", "wizard", "ninja", "superhero"):
        im = Image.new("RGBA", (36, 36))
        d = ImageDraw.Draw(im)
        if name == "astronaut":
            d.ellipse((4, 3, 31, 31), "#CAE6F5", dark)
            d.arc((7, 5, 28, 27), 205, 260, "white", 2)
        if name == "superhero":
            d.polygon([(10, 21), (1, 33), (17, 30), (34, 33), (26, 21)], "#AF2744")
        for side in (-1, 1):
            x = 18 + side * 13
            d.ellipse((x-3, 13, x+3, 20), orange)
            d.polygon([(x-2, 13), (x, 17), (x+2, 13)], (0, 0, 0, 0))
            d.line((x, 19, 18+side*7, 23), orange, 2)
            for dx in (4, 8):
                d.line((18+side*dx, 25, 18+side*(dx+2), 30), dark, 2)
        d.rounded_rectangle((7, 12, 28, 27), 5, orange, dark)
        if name in ("ninja", "superhero"):
            d.rectangle((8, 15, 27, 21), dark if name == "ninja" else "#155ACC")
        for x in (13, 22):
            d.rectangle((x-1, 16, x+1, 20), "white")
            d.rectangle((x, 18, x+1, 20), dark)
        d.line((16, 23, 19, 23), dark)
        if name == "pirate":
            d.polygon([(6, 14), (3, 7), (12, 9), (17, 4), (23, 9), (32, 7), (29, 14)], dark)
            d.rectangle((16, 9, 19, 11), "white")
            d.ellipse((10, 16, 16, 21), dark)
        if name == "wizard":
            d.polygon([(6, 14), (16, 1), (20, 2), (26, 12), (31, 14)], "#703DAE")
            d.rectangle((10, 11, 25, 12), gold)
        if name == "cowboy":
            d.rounded_rectangle((10, 5, 25, 14), 3, "#AF6933")
            d.rectangle((10, 10, 25, 12), dark)
            d.rectangle((4, 12, 31, 14), "#AF6933")
        im.resize((576, 576), Image.Resampling.NEAREST).save(folder / (name + ".png"))


def assets(dest, name):
    (dest / "out").mkdir(exist_ok=True)
    public = dest / "public"
    public.mkdir(exist_ok=True)
    sounds(public)
    if name == "kinetic-studio":
        stickers(public)
    else:
        (dest / "videos").mkdir(exist_ok=True)
        costumes(public / "crabs")
        # zones.tsx refers to a per-order presenter timeline. The test sheet has no presenter.
        (dest / "segments.ts").write_text(
            "export const SEGMENTS = [{mode:'V', start:0, end:120}];\n", encoding="utf-8"
        )
        if sys.prefix != sys.base_prefix:
            (dest / ".whisper").symlink_to(sys.prefix, target_is_directory=True)
        else:
            python = dest / ".whisper/bin/python"
            python.parent.mkdir(parents=True)
            python.symlink_to(sys.executable)
    (dest / ".vf-template").write_text(name + "\n", encoding="ascii")


def check_frame(dest, name, browser=None):
    crab = name == "skill-studio"
    composition, frame = ("CrabTest", 0) if crab else ("Reel", 45)
    cmd = ["node", "node_modules/@remotion/cli/remotion-cli.js", "still", "src/index.ts",
           composition, f"--frame={frame}", "out/check.png"]
    if browser:
        cmd.append(f"--browser-executable={browser}")
    subprocess.run(cmd, check=True, timeout=600, cwd=dest)
    with Image.open(dest / "out/check.png") as img:
        if img.size != (1080, 1920) or not any(a != b for a, b in img.convert("RGB").getextrema()):
            raise RuntimeError(f"{name}: контрольный кадр пуст или неверного размера.")


def prepare(root, check=False, browser=None):
    root.mkdir(exist_ok=True, parents=True)
    for name, template in TEMPLATES.items():
        target = root / name
        if target.is_symlink() or (target.exists() and (not target.is_dir() or any(target.iterdir()))):
            print(f"Пропускаю существующую студию {target}.")
            continue
        print(f"Подготовка {target}...", flush=True)
        with tempfile.TemporaryDirectory(dir=root, prefix=".setup-") as work:
            dest = Path(work) / name
            shutil.copytree(template, dest, ignore=shutil.ignore_patterns(
                "node_modules", ".git", ".env*", ".npmrc", "*.prev-*", "__pycache__", "out", ".cache"
            ))
            dest.chmod(0o750)
            assets(dest, name)
            subprocess.run(
                ["npm", "ci", "--no-audit", "--no-fund", "--ignore-scripts"],
                cwd=dest, check=True, timeout=900,
            )
            # Remotion otherwise tries to chmod its executables during the first render.
            for package in (dest / "node_modules/@remotion").glob("compositor-linux-*"):
                for tool in ("remotion", "ffmpeg", "ffprobe"):
                    binary = package / tool
                    if binary.is_file() and not binary.is_symlink():
                        binary.chmod(0o755)
            subprocess.run(["node", "node_modules/typescript/bin/tsc", "--noEmit"],
                           cwd=dest, check=True, timeout=180)
            if check:
                check_frame(dest, name, browser)
            # POSIX rename refuses a nonempty destination if another installer won the race.
            dest.rename(target)
        print(f"Готово: {target}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("/srv/video-factory"))
    parser.add_argument("--check-frames", action="store_true", help="Render one PNG per studio")
    parser.add_argument("--browser", type=Path, help="Chromium executable for frame checks")
    args = parser.parse_args()
    if os.name != "posix" or os.geteuid() == 0:
        parser.error("Запустите из Docker или Linux/WSL под обычным пользователем, без sudo.")
    if args.browser and not args.browser.is_file():
        parser.error("Укажите файл браузера.")
    try:
        prepare(args.root.resolve(), args.check_frames, args.browser.resolve() if args.browser else None)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Установка не завершена. {error}\n")


if __name__ == "__main__":
    main()
