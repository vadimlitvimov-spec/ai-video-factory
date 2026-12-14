#!/usr/bin/env bash
# Start a new video from a voiceover. Creates videos/<slug>/ with its own kit copy,
# public folder, stereo voice, word timings and a skeleton composition.
# Stops if the slug exists, so a new reel never starts on top of an old one.
# CONTINUE=1 re-runs it on your own reel and keeps your scenes and kit edits.
#
# usage: bash new_video.sh <audio file> <slug> [lang]
#   slug: latin letters, digits and hyphens, e.g. mods-claude-code (it becomes the composition id)
set -euo pipefail
source "$(dirname "$0")/_env.sh"

AUDIO="${1:-}"; SLUG="${2:-}"; LANG_="${3:-ru}"
[ -n "$AUDIO" ] && [ -n "$SLUG" ] || die "usage: new_video.sh <audio> <slug> [lang]"
[ -f "$AUDIO" ] || die "no such audio: $AUDIO"
[[ "$SLUG" =~ ^[a-z0-9][a-z0-9-]*$ ]] || die "slug must be lowercase latin/digits/hyphens"
[ -d "$STUDIO/node_modules/remotion" ] || die "studio not ready — run setup_studio.sh first"

V="$STUDIO/videos/$SLUG"
# every run starts clean: an old folder means old scenes and an old storyboard the chat would just copy
if [ -d "$V" ] && [ "${CONTINUE:-}" != "1" ]; then
	die "videos/$SLUG already exists. New reel: pick a new slug and do not open the old folder. Continuing your own reel from this same chat: CONTINUE=1"
fi
mkdir -p "$V/public" "$STUDIO/out"

# 1) own copy of the kit: edit it freely, nobody else sees the edits
if [ ! -d "$V/kit" ]; then
	mkdir -p "$V/kit"
	# only technique: captions, transitions, camera, crab, windows, real icons. Sets and props are drawn for each phrase.
	for f in ui motion acts logos screens sfx real; do cp "$STUDIO/src/$f.tsx" "$V/kit/"; done
	cp "$STUDIO/src/brands.ts" "$V/kit/"
	cp -r "$STUDIO/public/sfx" "$STUDIO/public/crabs" "$V/public/"
	mkdir -p "$V/public/assets"
fi

# reference breakdown: the first creative step, the other scripts refuse to run until it is filled in
"$WHISPER_PY" -I "$SKILL_DIR/scripts/etalon.py" init "$SLUG"

# 2) voice as 48 kHz stereo WAV. A mono file loses ~3 dB when Remotion mixes it, so mono is duplicated to both channels.
CH=$($FFPROBE -v error -select_streams a:0 -show_entries stream=channels -of csv=p=0 "$AUDIO" | tr -d '\r')
if [ "$CH" = "1" ]; then AF=(-af "pan=stereo|c0=c0|c1=c0"); else AF=(-ac 2); fi
$FFMPEG -hide_banner -loglevel error -y -i "$AUDIO" "${AF[@]}" -ar 48000 -c:a pcm_s16le "$V/public/vo.wav"
echo "voice: $V/public/vo.wav (source channels: $CH)"

# 3) word timings
F32="$STUDIO/out/$SLUG.vo16k.f32"
$FFMPEG -hide_banner -loglevel error -y -i "$V/public/vo.wav" -ac 1 -ar 16000 -f f32le "$F32"
[ -x "$WHISPER_PY" ] || die "python venv missing — run setup_studio.sh"
"$WHISPER_PY" -I "$SKILL_DIR/scripts/transcribe.py" "$F32" "$V" --lang "$LANG_" 2>&1 | grep -v -i -E "warn|symlink|developer mode" || true
rm -f "${F32:?}"
[ -f "$V/words.json" ] || die "transcription failed"

# 4) skeleton (only if the video does not exist yet)
DUR=$("$WHISPER_PY" -I -c "import json,math,sys; d=json.load(open(sys.argv[1],encoding='utf-8'))['duration']; print(math.ceil((d+0.7)*30))" "$V/words.json")
[ -f "$V/tsconfig.json" ] || cat > "$V/tsconfig.json" <<JSON
{"extends": "../../tsconfig.json", "include": ["./"]}
JSON
[ -f "$V/index.ts" ] || cat > "$V/index.ts" <<TS
import {registerRoot} from 'remotion';
import {Root} from './Root';
registerRoot(Root);
TS
[ -f "$V/Root.tsx" ] || cat > "$V/Root.tsx" <<TSX
import React from 'react';
import {Composition} from 'remotion';
import {Video, DURATION} from './Video';

export const Root: React.FC = () => (
	<Composition id="$SLUG" component={Video} width={1080} height={1920} fps={30} durationInFrames={DURATION} defaultProps={{voice: true, sfx: true}} />
);
TSX
if [ ! -f "$V/Video.tsx" ]; then
cat > "$V/Video.tsx" <<TSX
import React from 'react';
import {AbsoluteFill, Audio, staticFile} from 'remotion';
import {SANS, Scene, DotGrid, Caption, ws, C, CAP} from './kit/ui';
import {Sfx, Ev, typing} from './kit/sfx';

// Video "$SLUG". Word timings: ./words.txt. Scenes go to ./scenes*.tsx
export const DURATION = $DUR; // frames @30fps = voice + 0.7 s tail

const SFX: Ev[] = [
	// ['whoosh', t - 0.22, 0.3] on transitions, ['pop', t, 0.24] on appearances, ['click', t, 0.42], ['ding', t, 0.26], ...typing(a, b, 0.06)
];

const Placeholder = () => (
	<Scene id="placeholder" from={0} to={DURATION / 30}>
		<DotGrid />
		<Caption y={CAP} lines={[{size: 46, weight: 500, color: C.lead, words: ws('сцены@0.1 ещё@0.3 не@0.5 собраны@0.7')}]} />
	</Scene>
);

export const Video: React.FC<{voice?: boolean; sfx?: boolean}> = ({voice = true, sfx = true}) => (
	<AbsoluteFill style={{background: '#FFFFFF', fontFamily: SANS, overflow: 'hidden'}}>
		<Placeholder />
		{voice ? <Audio src={staticFile('vo.wav')} /> : null}
		{sfx ? <Sfx events={SFX} /> : null}
	</AbsoluteFill>
);
TSX
fi

echo "duration: $DUR frames"
echo "words:    $V/words.txt"
echo "code:     $V/Video.tsx"
