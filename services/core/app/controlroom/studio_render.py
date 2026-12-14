"""Build a narrated, isolated Remotion composition using one installed studio."""
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave

from .local_render import FPS, MAX_TITLE, RATE, _check_video
from .local_render.speech import narrate, plan


TEMPLATES = Path(__file__).with_name("studio_templates")
STUDIOS = {
    "crab": ("skill-studio", ("ui.tsx", "motion.tsx")),
    "kinetic": ("kinetic-studio", ("lib/anim.ts", "lib/ChannelTheme.tsx")),
}


def _browser():
    configured = os.getenv("VF_CHROMIUM_EXECUTABLE")
    if configured:
        binary = Path(configured)
    else:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            binary = Path(pw.chromium.executable_path)
        # Playwright installs both Chromium and a matching headless shell.
        # The latter avoids an initial viewport resize on the first captured frames.
        version = binary.parents[1].name.removeprefix("chromium-")
        base = binary.parents[2] / ("chromium_headless_shell-" + version)
        for shell in base.glob("*/*headless*"):
            if shell.name in ("chrome-headless-shell", "headless_shell", "chrome-headless-shell.exe"):
                binary = shell
                break
    if not binary.is_file() or not os.access(binary, os.X_OK):
        raise RuntimeError("Установите Chromium командой playwright install chromium.")
    return binary.resolve()


def _timeline(parts, starts, title):
    frames = max(len(parts), math.ceil(max(1.5, starts[-1] + .33) * FPS))
    # Even rapid speech must leave at least one frame per phrase. No gaps or overlap.
    cuts = [0]
    for i, t in enumerate(starts[1:-1], 1):
        cuts.append(min(frames - len(parts) + i, max(cuts[-1] + 1, round(t * FPS))))
    cuts.append(frames)
    return {
        "title": title, "frames": frames, "fps": FPS,
        "scenes": [
            {"line": line, "motif": motif, "start": cuts[i], "duration": cuts[i+1] - cuts[i]}
            for i, (line, motif) in enumerate(parts)
        ],
    }


def _project(dest, source, studio):
    """Reuse the pinned packages, never change the studio or copy user folders."""
    modules = source / "node_modules"
    cli = modules / "@remotion/cli/remotion-cli.js"
    if not cli.is_file():
        raise RuntimeError("Студия не установлена. Запустите scripts/prepare-studios.py.")
    (dest / "node_modules").symlink_to(modules, target_is_directory=True)
    shutil.copyfile(source / "package.json", dest / "package.json")
    shutil.copyfile(TEMPLATES / "entry.tsx", dest / "entry.tsx")
    shutil.copyfile(TEMPLATES / f"{studio}.tsx", dest / "scene.tsx")
    # Keep only the components in use. The original font modules fetch dozens of
    # webfonts on import, so redirect those imports in this private copy only.
    for rel in STUDIOS[studio][1]:
        code = (source / "src" / rel).read_text(encoding="utf-8")
        code = re.sub(r"""from ['"]@remotion/google-fonts/[\w-]+['"]""", "from './fonts'", code)
        target = dest / rel
        target.parent.mkdir(exist_ok=True)
        target.write_text(code, encoding="utf-8")
    if studio == "crab":
        (dest / "fonts.ts").write_text(
            "export const loadFont = (...args: unknown[]) => ({fontFamily: 'DejaVu Sans'});\n")
    else:
        (dest / "lib/tokens.ts").write_text("export const F = {inter: 'DejaVu Sans'};\n")
    return cli


def _render_cut(project, cli, browser, frames):
    # No npm/npx, shell, provider credentials, dynamic JS, remote assets or user CLI flags.
    env = {k: v for k, v in os.environ.items() if k in {
        "PATH", "HOME", "LANG", "LD_LIBRARY_PATH", "TMPDIR", "TMP", "TEMP",
        "SYSTEMROOT", "SystemRoot", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
    }}
    mode = "headless-shell" if "headless" in browser.name else "chrome-for-testing"
    args = [
        "node", str(cli), "render", "entry.tsx", "FactoryCut", "picture.mp4",
        f"--browser-executable={browser}", f"--chrome-mode={mode}",
        "--concurrency=2", "--codec=h264", "--crf=17", "--muted", "--log=error",
        "--bundle-cache=false", "--color-space=bt709", "--pixel-format=yuv420p",
    ]
    try:
        subprocess.run(args, cwd=project, check=True, env=env, stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL,
                       timeout=180 + frames)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("Remotion не собрал сцены. Проверьте Chromium и журнал панели.") from exc


def render(work: Path, text: str, *, title: str = "", scenes=None, voice_id="",
           progress=None, studio="kinetic") -> Path:
    if studio not in STUDIOS:
        raise ValueError("Выберите Kinetic или «Краб».")
    title = " ".join(title.split())
    if len(title) > MAX_TITLE:
        raise ValueError(f"Сократите заголовок до {MAX_TITLE} знаков.")
    parts = plan(text, scenes)
    for tool in ("node", "ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise RuntimeError(f"Для сборки нужен {tool}. Запустите установщик.")
    root = Path(os.getenv("VF_STUDIO_ROOT") or "/srv/video-factory").resolve()
    source = root / STUDIOS[studio][0]
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    send = progress or (lambda stage: None)
    with tempfile.TemporaryDirectory(dir=work, prefix=".studio-") as tmp:
        project = Path(tmp)
        cli = _project(project, source, studio)
        browser = _browser()
        send("Озвучка")
        pcm, starts = narrate(work, parts, voice_id.strip())
        order = _timeline(parts, starts, title)
        frames = order["frames"]
        # The only variable input is a JSON resource, never JavaScript or markup.
        (project / "timeline.json").write_text(json.dumps(order), encoding="utf-8")
        with wave.open(str(project / "voice.wav"), "wb") as track:
            track.setparams((1, 2, RATE, 0, "NONE", ""))
            track.writeframes(pcm.ljust(round(frames * RATE / FPS) * 2, b"\x00"))
        send("Сборка ролика")
        _render_cut(project, cli, browser, frames)
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-i", "picture.mp4", "-i", "voice.wav",
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac",
            "-af", "highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar", "48000", "-b:a", "128k", "-movflags", "+faststart", "final.mp4",
        ], cwd=project, check=True, timeout=180)
        send("Проверка MP4")
        output = project / "final.mp4"
        _check_video(output, frames)
        return output.replace(work / "final.mp4")
