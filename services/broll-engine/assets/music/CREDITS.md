# Music credits

## Pack `own-broll-music-v3` (in use)

| File | Source | Start | Loop end |
|---|---|---|---|
| `track-1111.mp3` | supplied by the owner on 2026-10-21 (`1111.mp3`, no tags) | 0 s | 73.41 s |

The owner replaced the stomps with this track and chose its level by ear («+8 дБ», 2026-10-21): the pack gives it
`bed_offset_db` +2 and its own masking rule `under_voice_lu` −5. `stomps-percussion` below stays in the pack for
orders made before.

## Pack `own-broll-music-v2` (replaced 2026-10-21)

| File | Source | Start | Loop end |
|---|---|---|---|
| `stomps-percussion.mp3` | [Pixabay](https://pixabay.com/), bombinsound — «Stomps Percussion» (ID 544149), Pixabay Content License | 9.185 s | 101.485 s |

Supplied by the owner on 2026-10-02 and approved by ear on the Laya order: the bed starts at 9.185 s of the
file, has no drop and sits at −16 LUFS before ducking. Pixabay tracks can be claimed by YouTube Content ID
when the author registered them there; the owner chose it knowing this.

## Pack `own-broll-music-v1` (rejected 2026-10-02, not offered)

The three instrumental beds below were generated for the shop on 2026-10-02 with
[ElevenLabs Music](https://elevenlabs.io/music) (`music_v2_5`, `force_instrumental`) on the owner's paid
ElevenLabs plan, through the shop's own API key. The owner rejected them («вообще не очень вышло»); the files
stay here for history only.

| File | Mood | BPM | Loop end |
|---|---|---|---|
| `bed-warm-house.mp3` | warm deep-house — confident, friendly; tool overviews | 118 | 57.0 s |
| `bed-bright-tech.mp3` | bright future-pop — news, launches | 122 | 60.0 s |
| `bed-chill-beat.mp3` | chill hip-hop — tutorials, step-by-step | 90 | 59.5 s |

`music-pack.json` holds per-file SHA-256, measured loudness (EBU R128), the start and loop points. The files
are frozen: `obr` checks the SHA before mixing and never regenerates them per order.
