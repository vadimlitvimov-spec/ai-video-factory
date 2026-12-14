#!/usr/bin/env python3
"""Generate royalty-free procedural starter SFX & background music via FFmpeg.

Because third-party stock audio files are not redistributed in the repository,
this helper synthesizes clean placeholder sound effects and ambient loops using
FFmpeg lavfi filters, then synchronizes SHA-256 hashes and durations into
sfx-pack.json and music-pack.json so obr.py / sfx_auto.py pass verification out
of the box.

Replace any generated .mp3/.wav with your own licensed tracks at any time and
run `--sync-hashes` to update the manifests.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SFX_DIR = REPO_ROOT / 'services' / 'broll-engine' / 'assets' / 'sfx'
MUSIC_DIR = REPO_ROOT / 'services' / 'broll-engine' / 'assets' / 'music'

SFX_FILTERS = {
    'whoosh-short': ("anoisesrc=d=0.6:c=pink:a=0.18", "bandpass=f=900:width_type=h:w=1200,afade=t=in:d=0.12,afade=t=out:st=0.25:d=0.35"),
    'whoosh-cinematic': ("anoisesrc=d=5.6:c=brown:a=0.22", "bandpass=f=420:width_type=h:w=550,afade=t=in:d=1.6,afade=t=out:st=3.6:d=2.0"),
    'pop': ("sine=f=520:d=0.18", "afade=t=in:d=0.005,afade=t=out:st=0.04:d=0.14,volume=0.35"),
    'pop-dense': ("sine=f=540:d=0.20", "afade=t=in:d=0.004,afade=t=out:st=0.05:d=0.15,volume=0.55,alimiter=limit=0.8"),
    'click': ("sine=f=1800:d=0.07", "afade=t=out:st=0.01:d=0.06,volume=0.30"),
    'click-dense': ("sine=f=1850:d=0.08", "afade=t=out:st=0.01:d=0.07,volume=0.50,alimiter=limit=0.8"),
    'key-press': ("sine=f=1200:d=0.06", "afade=t=out:st=0.008:d=0.05,volume=0.18"),
    'typing': ("anoisesrc=d=1.55:c=white:a=0.08", "bandpass=f=2400:width_type=h:w=1000,tremolo=f=11:d=0.85,afade=t=out:st=1.3:d=0.25"),
    'typing-dense': ("anoisesrc=d=1.9:c=white:a=0.14", "bandpass=f=2400:width_type=h:w=1000,tremolo=f=11:d=0.85,alimiter=limit=0.75,afade=t=out:st=1.65:d=0.25"),
    'notification': ("sine=f=880:d=0.55", "afade=t=in:d=0.01,afade=t=out:st=0.15:d=0.40,volume=0.28"),
    'impact-bass-1': ("sine=f=68:d=1.6", "afade=t=in:d=0.005,afade=t=out:st=0.15:d=1.45,volume=0.55"),
    'impact-bass-2': ("sine=f=54:d=1.9", "afade=t=in:d=0.005,afade=t=out:st=0.20:d=1.70,volume=0.60"),
    'glitch-1': ("anoisesrc=d=1.0:c=white:a=0.15", "highpass=f=1500,tremolo=f=28:d=0.9,afade=t=out:st=0.7:d=0.3"),
    'glitch-2': ("anoisesrc=d=1.2:c=pink:a=0.18", "bandpass=f=1200:width_type=h:w=1600,tremolo=f=19:d=0.9,afade=t=out:st=0.85:d=0.35"),
    'glitch-3': ("anoisesrc=d=1.0:c=pink:a=0.12", "bandpass=f=1900:width_type=h:w=900,tremolo=f=24:d=0.85,afade=t=out:st=0.75:d=0.25"),
    'error': ("sine=f=240:d=0.6", "afade=t=in:d=0.01,afade=t=out:st=0.2:d=0.4,volume=0.25"),
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=noprint_wrappers=1:nokey=1', str(path)],
        text=True,
    ).strip()
    return round(float(out), 3)


def synth_audio(out_path: Path, src: str, af: str) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i', src, '-af', af, '-ar', '48000', '-ac', '2']
    if out_path.suffix.lower() == '.mp3':
        cmd += ['-c:a', 'libmp3lame', '-b:a', '192k']
    else:
        cmd += ['-c:a', 'pcm_s16le']
    cmd.append(str(out_path))
    subprocess.run(cmd, check=True)


def generate_sfx(sync_only: bool, update_manifest: bool) -> None:
    manifest_path = SFX_DIR / 'sfx-pack.json'
    data = json.loads(manifest_path.read_text(encoding='utf-8'))
    changed = 0
    for key, entry in data.get('sounds', {}).items():
        target = SFX_DIR / entry['file']
        if not target.exists() and not sync_only:
            src, af = SFX_FILTERS.get(key, ("sine=f=660:d=0.35", "afade=t=out:st=0.08:d=0.27,volume=0.25"))
            synth_audio(target, src, af)
            print(f'[sfx] generated {target.name}')
        if target.exists() and update_manifest:
            entry['sha256'] = sha256_file(target)
            entry['duration'] = probe_duration(target)
            changed += 1
    if update_manifest and changed:
        manifest_path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print(f'[sfx] synced {changed} hashes in {manifest_path.name}')


def generate_music(sync_only: bool, update_manifest: bool) -> None:
    manifest_path = MUSIC_DIR / 'music-pack.json'
    data = json.loads(manifest_path.read_text(encoding='utf-8'))
    changed = 0
    for key, entry in data.get('tracks', {}).items():
        target = MUSIC_DIR / entry['file']
        dur = max(float(entry.get('duration', 88.0)), float(entry.get('loop_end', 75.0)) + 2.0)
        if not target.exists() and not sync_only:
            # Soft warm procedural synth pad with subtle pulse (100% original, zero copyright)
            src = f"aevalsrc=0.07*sin(2*PI*110*t)*(0.6+0.4*sin(2*PI*2*t))+0.05*sin(2*PI*165*t)+0.04*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*0.5*t)):s=48000:d={dur:.2f}"
            af = f"lowpass=f=900,afade=t=in:d=0.5,afade=t=out:st={dur-1.5:.2f}:d=1.5"
            synth_audio(target, src, af)
            print(f'[music] generated {target.name} ({dur:.1f}s)')
        if target.exists() and update_manifest:
            entry['sha256'] = sha256_file(target)
            entry['duration'] = probe_duration(target)
            changed += 1
    if update_manifest and changed:
        manifest_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'[music] synced {changed} hashes in {manifest_path.name}')


def main() -> int:
    ap = argparse.ArgumentParser(description='Generate starter procedural SFX & music assets via FFmpeg.')
    ap.add_argument('--sync-hashes', action='store_true', help='Only recompute SHA-256/duration for existing files without generating missing ones.')
    ap.add_argument('--no-manifest-update', action='store_true', help='Generate audio files without modifying sfx-pack.json/music-pack.json.')
    args = ap.parse_args()

    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):
        print('ERROR: ffmpeg and ffprobe must be installed and on PATH.', file=sys.stderr)
        return 1

    generate_sfx(sync_only=args.sync_hashes, update_manifest=not args.no_manifest_update)
    generate_music(sync_only=args.sync_hashes, update_manifest=not args.no_manifest_update)
    print('Starter audio assets ready.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
