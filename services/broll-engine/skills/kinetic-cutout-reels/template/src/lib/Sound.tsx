// Звуки нашего цеха (studio-graphics/public/sfx) с жёсткой блокировкой запрещённых звонов.
// ВАЖНО: в финальной сборке лучше сводить через scripts/mix_channel.mjs (выравнивает голос к -15.5 LUFS,
// музыку к -27 LUFS и накладывает эти же cues с калибровкой SFX_DB - 1.5 дБ и лимитером -1.5 dBFS).
import React from "react";
import { Audio, Sequence, staticFile, interpolate } from "remotion";

export const BANNED_SFX: ReadonlySet<string> = new Set([
  "ding",
  "powerup",
  "levelup",
  "riser",
  "forge",
  "chime",
  "notify",
  "ping",
  "sparkle",
]);

export type SfxKind =
  | "click"
  | "type"
  | "whoosh"
  | "thud"
  | "confirm"
  | "shutter"
  | "pop"
  | "key"
  | "impact"
  | "tick"
  | "swipe"
  | "snap"
  | "scan"
  | "slide"
  | "fan"
  | "pen"
  | "clack"
  | "paper"
  | "press";

/** Калибровка цеха (дБ от пика файла относительно голоса −14/−15 LUFS) */
export const SFX_DB: Record<SfxKind, number> = {
  click: -12,
  type: -19,
  whoosh: -18,
  thud: -19,
  confirm: -24,
  shutter: -16,
  pop: -17,
  key: -14,
  impact: -16,
  tick: -16,
  swipe: -16,
  snap: -17,
  scan: -22,
  slide: -19,
  fan: -18,
  pen: -20,
  clack: -16,
  paper: -22,
  press: -17,
};

export type StudioCue = { kind: SfxKind; at: number; db?: number; dur?: number };

export const StudioSfx: React.FC<{ cues: StudioCue[]; gainDb?: number }> = ({ cues, gainDb = -1.5 }) => (
  <>
    {cues
      .filter((c) => !BANNED_SFX.has(c.kind))
      .map((c, i) => {
        const db = (c.db ?? SFX_DB[c.kind] ?? -18) + gainDb;
        return (
          <Sequence key={i} from={Math.max(0, Math.round(c.at))} durationInFrames={c.dur ?? 30}>
            <Audio src={staticFile(`sfx/${c.kind}.wav`)} volume={Math.pow(10, db / 20)} />
          </Sequence>
        );
      })}
  </>
);

/** Генератор серии кликов набора текста в терминале/поле ввода (v4.0: чередует key/type с живой динамикой) */
export const typingCues = (startFrame: number, count = 6, stepFrames = 2.5): StudioCue[] => {
  const vel = [0, -2, -1, 0.8, -1.5, -0.5];
  return Array.from({ length: count }, (_, i) => {
    const kind: SfxKind = i % 2 === 0 ? "key" : "type";
    return {
      kind,
      at: Math.round(startFrame + i * stepFrames),
      db: SFX_DB[kind] + vel[i % vel.length],
      dur: 8,
    };
  });
};

/** v4.0 макрос перетаскивания карточки: мягкий pop при захвате + чёткий snap при отпускании */
export const dragCues = (pickFrame: number, dropFrame = pickFrame + 12): StudioCue[] => [
  { kind: "pop", at: pickFrame, db: SFX_DB.pop - 2, dur: 12 },
  { kind: "snap", at: Math.max(pickFrame + 2, dropFrame), db: SFX_DB.snap, dur: 14 },
];

/** v4.0 макрос быстрого каскада карточек/строк: 4 нарастающих tick */
export const cascadeCues = (startFrame: number, count = 4, stepFrames = 3): StudioCue[] =>
  Array.from({ length: count }, (_, i) => ({
    kind: "tick" as const,
    at: Math.round(startFrame + i * stepFrames),
    db: SFX_DB.tick - 3 + (3 * i) / Math.max(1, count - 1),
    dur: 8,
  }));

/** v4.0 макрос зачёркивания / выделения маркером */
export const slashCue = (at: number): StudioCue => ({ kind: "pen", at, db: SFX_DB.pen, dur: 14 });

// drops: [кадр начала провала, кадр возврата] — музыка уходит почти в ноль за 4 кадра и возвращается ударом
export const MusicBed: React.FC<{
  src: string;
  volume?: number;
  drops?: [number, number][];
  fadeOutAt?: number;
  total: number;
}> = ({ src, volume = 0.18, drops = [], fadeOutAt, total }) => (
  <Audio
    src={staticFile(src)}
    volume={(f) => {
      let v = volume;
      for (const [a, b] of drops) {
        if (f >= a - 4 && f < b) {
          v *= interpolate(f, [a - 4, a], [1, 0.04], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
        }
      }
      if (fadeOutAt !== undefined) {
        v *= interpolate(f, [fadeOutAt, total], [1, 0], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        });
      }
      return v;
    }}
  />
);

// Совместимость со старыми примерами (CoffeeExample / TechniqueDemos) — запрещённые ding/riser молча пропускаются
export const Sfx: React.FC<{
  at: number;
  kind: string;
  vol?: number;
  volume?: number;
  offset?: number;
}> = ({ at, kind, vol, volume, offset = 0 }) => {
  if (BANNED_SFX.has(kind)) return null;
  const fallbackDb = (SFX_DB as Record<string, number>)[kind];
  const finalVol = vol ?? volume ?? (fallbackDb !== undefined ? Math.pow(10, (fallbackDb - 1.5) / 20) : 0.2);
  return (
    <Sequence from={Math.max(0, Math.round(at - offset))} durationInFrames={45}>
      <Audio src={staticFile(`sfx/${kind}.wav`)} volume={finalVol} />
    </Sequence>
  );
};
