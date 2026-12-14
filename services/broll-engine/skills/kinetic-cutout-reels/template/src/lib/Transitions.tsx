// Живые переходы v4.0 (10 типов из разбора топ-30 @InsiderForce + топ-30 @pronin.media):
// v3.0: SlidePush, ZoomThrough, HardBeatCut, PanoramaTrack
// v4.0: DiagonalWipe, IrisWipe, VerticalThread, RotateWhip3D, FlashBloom, BlurPopOver
import React from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { easeOut, lerp, map, prog, smooth, smoothOut } from "./anim";
import { CH } from "./ChannelTheme";

// ── 1. SlidePush ────────────────────────────────────────────────────────────
// Направленный проезд камеры влево/вправо/вверх/вниз с лёгким смазом движения (#07, #09, #17, #18)
export const SlidePush: React.FC<{
  dur?: number;
  dir?: "left" | "right" | "up" | "down";
  inF?: number;
  outF?: number;
  first?: boolean;
  last?: boolean;
  children: React.ReactNode;
}> = ({ dur, dir = "left", inF = 10, outF = 10, first, last, children }) => {
  const f = useCurrentFrame();
  const { width: W, height: H, durationInFrames } = useVideoConfig();
  const D = dur ?? durationInFrames;

  const pin = first ? 1 : smoothOut(prog(f, 0, inF));
  const pout = last ? 0 : smooth(prog(f, D - outF, outF));

  let tx = 0;
  let ty = 0;
  if (dir === "left") {
    tx = (1 - pin) * W * 0.85 - pout * W * 0.85;
  } else if (dir === "right") {
    tx = -(1 - pin) * W * 0.85 + pout * W * 0.85;
  } else if (dir === "up") {
    ty = (1 - pin) * H * 0.55 - pout * H * 0.55;
  } else {
    ty = -(1 - pin) * H * 0.55 + pout * H * 0.55;
  }

  const vel = (1 - pin) * pin * 4 + pout * (1 - pout) * 4;
  const blur = vel * W * 0.011;
  const op = (first ? 1 : Math.min(1, pin * 1.4)) * (last ? 1 : Math.max(0, 1 - pout * 1.15));

  return (
    <AbsoluteFill
      style={{
        transform: `translate(${tx}px, ${ty}px)`,
        opacity: op,
        filter: blur > 0.3 ? `blur(${blur}px)` : undefined,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

// ── 2. ZoomThrough ──────────────────────────────────────────────────────────
// Плотный наезд камеры с расфокусом — нырок внутрь экрана/портала (#03, #04, #10 иллюминатор)
export const ZoomThrough: React.FC<{
  dur?: number;
  inF?: number;
  outF?: number;
  first?: boolean;
  last?: boolean;
  origin?: string;
  outScale?: number; // для пролёта сквозь портал ставь 2.4
  children: React.ReactNode;
}> = ({ dur, inF = 10, outF = 10, first, last, origin = "50% 45%", outScale = 1.32, children }) => {
  const f = useCurrentFrame();
  const { width: W, durationInFrames } = useVideoConfig();
  const D = dur ?? durationInFrames;

  const pin = first ? 1 : easeOut(prog(f, 0, inF));
  const pout = last ? 0 : smooth(prog(f, D - outF, outF));
  const sc = lerp(0.84, 1, pin) * lerp(1, outScale, pout);
  const op = pin * (1 - pout);
  const blur = (1 - pin) * W * 0.014 + pout * W * 0.02;

  return (
    <AbsoluteFill
      style={{
        transform: `scale(${sc})`,
        transformOrigin: origin,
        opacity: op,
        filter: blur > 0.3 ? `blur(${blur}px)` : undefined,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

// ── 3. HardBeatCut ──────────────────────────────────────────────────────────
// Чистый быстрый сброс / полярный флип на ударном слове (в паре с провалом музыки, #02, #05, #14)
export const HardBeatCut: React.FC<{
  dur?: number;
  first?: boolean;
  last?: boolean;
  instant?: boolean; // 1-кадровый жёсткий флип (#05 00:06 «да шучу», #14 00:25 алый слайд)
  children: React.ReactNode;
}> = ({ dur, first, last, instant = false, children }) => {
  const f = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const D = dur ?? durationInFrames;
  if (instant) {
    return <AbsoluteFill>{children}</AbsoluteFill>;
  }
  const pin = first ? 1 : smoothOut(prog(f, 0, 4));
  const pout = last ? 0 : smooth(prog(f, D - 4, 4));
  const sc = lerp(0.97, 1, pin);
  return (
    <AbsoluteFill style={{ opacity: pin * (1 - pout), transform: `scale(${sc})` }}>
      {children}
    </AbsoluteFill>
  );
};

// ── 4. PanoramaTrack ────────────────────────────────────────────────────────
// Непрерывная горизонтальная панорама камеры по общему миру без склеек (#18, #29)
export type PanStop = { at: number; x: number; dur?: number };

export const PanoramaTrack: React.FC<{
  stops: PanStop[];
  children: React.ReactNode;
}> = ({ stops, children }) => {
  const f = useCurrentFrame();
  const { width: W } = useVideoConfig();

  let curX = stops.length ? stops[0].x : 0;
  for (let i = 1; i < stops.length; i++) {
    const prev = stops[i - 1];
    const next = stops[i];
    const d = next.dur ?? 14;
    if (f >= next.at) {
      const p = smoothOut(prog(f, next.at, d));
      curX = lerp(prev.x, next.x, p);
    }
  }

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          left: 0,
          top: 0,
          height: "100%",
          transform: `translateX(${-curX * W}px)`,
        }}
      >
        {children}
      </div>
    </div>
  );
};

// ── 5. DiagonalWipe (v4.0 — @pronin.media #09 00:12, 00:39) ─────────────────
// Наклонная ~18° диагональная шторка, мягко инвертирующая тему кадра (Свет ↔ Тьма)
export const DiagonalWipe: React.FC<{
  dur?: number;
  inF?: number;
  outF?: number;
  first?: boolean;
  last?: boolean;
  children: React.ReactNode;
}> = ({ dur, inF = 12, outF = 10, first, last, children }) => {
  const f = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const D = dur ?? durationInFrames;
  const pin = first ? 1 : smoothOut(prog(f, 0, inF));
  const pout = last ? 0 : smooth(prog(f, D - outF, outF));
  const xTop = lerp(-30, 130, pin);
  const xBot = xTop - 26;
  const clip =
    pin >= 0.99
      ? undefined
      : `polygon(0% 0%, ${xTop}% 0%, ${Math.max(0, xBot)}% 100%, 0% 100%)`;

  return (
    <AbsoluteFill style={{ clipPath: clip, opacity: 1 - pout }}>
      {children}
    </AbsoluteFill>
  );
};

// ── 6. IrisWipe (v4.0 — @pronin.media #30 00:23) ────────────────────────────
// Круговая цветовая шторка-ирис (clip-path: circle()), раскрывающаяся из верхней точки
export const IrisWipe: React.FC<{
  dur?: number;
  inF?: number;
  outF?: number;
  origin?: string;
  first?: boolean;
  last?: boolean;
  children: React.ReactNode;
}> = ({ dur, inF = 14, outF = 10, origin = "50% 18%", first, last, children }) => {
  const f = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const D = dur ?? durationInFrames;
  const pin = first ? 1 : smoothOut(prog(f, 0, inF));
  const pout = last ? 0 : smooth(prog(f, D - outF, outF));
  const r = lerp(0, 145, pin);

  return (
    <AbsoluteFill
      style={{
        clipPath: pin >= 0.99 ? undefined : `circle(${r}% at ${origin})`,
        opacity: 1 - pout,
      }}
    >
      {children}
    </AbsoluteFill>
  );
};

// ── 7. VerticalThread (v4.0 — @pronin.media #10 00:13–00:23, #26 00:24–00:29)
// Непрерывная вертикальная камера вдоль единой рисующейся пунктирной нити (2–4 экрана без склеек!)
export type ThreadStop = { at: number; y: number; dur?: number }; // y — смещение в долях H (0, 0.85, 1.7...)

export const VerticalThread: React.FC<{
  stops: ThreadStop[];
  totalScreens?: number;
  threadColor?: string;
  threadX?: number; // 0..1
  children: React.ReactNode;
}> = ({ stops, totalScreens = 3, threadColor = "rgba(150,155,165,0.45)", threadX = 0.5, children }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();

  let curY = stops.length ? stops[0].y : 0;
  for (let i = 1; i < stops.length; i++) {
    const prev = stops[i - 1];
    const next = stops[i];
    const d = next.dur ?? 18;
    if (f >= next.at) {
      curY = lerp(prev.y, next.y, smoothOut(prog(f, next.at, d)));
    }
  }

  const totalH = totalScreens * H;
  const tx = threadX * W;
  // Плавно изгибающаяся синусоидальная пунктирная нить вдоль всего вертикального трека
  let pathD = `M ${tx} ${H * 0.25}`;
  for (let s = 0; s < totalScreens; s++) {
    const y1 = (s + 0.55) * H;
    const y2 = (s + 0.85) * H;
    const yEnd = (s + 1.15) * H;
    const sway = (s % 2 === 0 ? 1 : -1) * W * 0.08;
    pathD += ` C ${tx + sway} ${y1}, ${tx - sway} ${y2}, ${tx} ${yEnd}`;
  }

  const maxY = stops.length ? stops[stops.length - 1].y : 1;
  const drawRatio = maxY > 0 ? Math.min(1, (curY + 0.45) / (maxY + 0.65)) : 1;

  return (
    <div style={{ position: "absolute", inset: 0, overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          left: 0,
          top: 0,
          width: W,
          height: totalH,
          transform: `translateY(${-curY * H}px)`,
        }}
      >
        <svg
          width={W}
          height={totalH}
          viewBox={`0 0 ${W} ${totalH}`}
          style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
        >
          <path
            d={pathD}
            fill="none"
            stroke={threadColor}
            strokeWidth={Math.max(2.5, W * 0.0036)}
            strokeLinecap="round"
            strokeDasharray="10 12"
            strokeDashoffset={(1 - drawRatio) * totalH * 0.9}
          />
        </svg>
        {children}
      </div>
    </div>
  );
};

// ── 8. RotateWhip3D (v4.0 — @pronin.media #29 00:34–00:36) ──────────────────
// 3D-пролёт камеры под углом (rotateY + motion blur), выпрямляющийся во фронтальный экран
export const RotateWhip3D: React.FC<{
  dur?: number;
  inF?: number;
  outF?: number;
  first?: boolean;
  last?: boolean;
  children: React.ReactNode;
}> = ({ dur, inF = 13, outF = 11, first, last, children }) => {
  const f = useCurrentFrame();
  const { width: W, durationInFrames } = useVideoConfig();
  const D = dur ?? durationInFrames;
  const pin = first ? 1 : easeOut(prog(f, 0, inF));
  const pout = last ? 0 : smooth(prog(f, D - outF, outF));
  const rotY = (1 - pin) * -28 + pout * 28;
  const tx = (1 - pin) * W * 0.22 - pout * W * 0.22;
  const sc = lerp(0.86, 1, pin) * lerp(1, 0.88, pout);
  const blur = (1 - pin) * W * 0.012 + pout * W * 0.014;
  const op = (first ? 1 : Math.min(1, pin * 1.4)) * (last ? 1 : 1 - pout);

  return (
    <AbsoluteFill style={{ perspective: `${W * 1.4}px` }}>
      <AbsoluteFill
        style={{
          transform: `translateX(${tx}px) rotateY(${rotY}deg) scale(${sc})`,
          opacity: op,
          filter: blur > 0.3 ? `blur(${blur}px)` : undefined,
        }}
      >
        {children}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

// ── 9. FlashBloom (v4.0 — @pronin.media #27 00:36–00:37) ────────────────────
// Чистая световая вспышка-блум на входе/выходе (идеальна при переходе из тёмного мира в белый)
export const FlashBloom: React.FC<{
  at: number;
  dur?: number;
  color?: string;
}> = ({ at, dur = 12, color = "#FFFFFF" }) => {
  const f = useCurrentFrame();
  const mid = at + dur * 0.45;
  const op = map(f, [at, mid, at + dur], [0, 0.96, 0], smooth);
  if (op <= 0.01) return null;
  return (
    <AbsoluteFill
      style={{
        background: `radial-gradient(circle at 50% 48%, ${color} 0%, ${color}EE 55%, ${color}00 100%)`,
        opacity: op,
        pointerEvents: "none",
        zIndex: 40,
      }}
    />
  );
};

// ── 10. BlurPopOver (v4.0 — @pronin.media #19 01:01, #21 00:04, #24 00:51) ──
// Глубина резкости (DOF): предыдущий контекст уезжает в мягкий блюр и масштаб, а поверх вылетает вердикт
export const BlurPopOver: React.FC<{
  blurAt: number;
  blurDur?: number;
  background: React.ReactNode;
  foreground: React.ReactNode;
}> = ({ blurAt, blurDur = 10, background, foreground }) => {
  const f = useCurrentFrame();
  const { width: W } = useVideoConfig();
  const bp = smoothOut(prog(f, blurAt, blurDur));

  return (
    <AbsoluteFill>
      <AbsoluteFill
        style={{
          transform: `scale(${lerp(1, 0.93, bp)})`,
          opacity: lerp(1, 0.42, bp),
          filter: bp > 0.02 ? `blur(${bp * W * 0.01}px)` : undefined,
        }}
      >
        {background}
      </AbsoluteFill>
      {f >= blurAt - 1 && <AbsoluteFill>{foreground}</AbsoluteFill>}
    </AbsoluteFill>
  );
};

void CH;
