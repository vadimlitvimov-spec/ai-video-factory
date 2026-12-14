import React from "react";
import { AbsoluteFill, Img, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { easeOut, lerp, map, prog, smooth, smoothOut } from "./anim";
import { F } from "./tokens";

// Точная фирменная палитра нашего канала (studio-graphics/src/lib/light/theme.tsx + skill-studio/src/ui.tsx)
export const CH = {
  bg: "#F4F2EE",
  bgWarm: "#EFECE5",
  card: "#FFFFFF",
  soft: "#EDE9E1",
  line: "#E2DCD2",
  ink: "#16161A",
  ink2: "#3A3A40",
  muted: "#7A766F",
  faint: "#C5BFB6",
  accent: "#C8623E",      // фирменная терракота канала
  coral: "#D97757",       // коралл Claude
  coralSoft: "#FBEAE3",
  coralLine: "#F0C3B1",
  select: "#2F6BFF",
  selectSoft: "#E8F0FF",
  green: "#229954",
  greenSoft: "#E3F6EB",
  red: "#D64533",
  redSoft: "#FDEAE7",
  gold: "#D49B2A",
  goldSoft: "#FFF4D4",
  highlight: "#FFE066",
  dark: "#16181D",
  darkCard: "#1F222A",
  darkBorder: "#2E323E",
  darkText: "#F3F2EE",
  darkMuted: "#9BA0B0",
} as const;

export const FONT = {
  lead:  { family: F.inter, weight: 600, size: 0.0255, track: -0.015 },
  sub:   { family: F.inter, weight: 500, size: 0.022,  track: -0.01 },
  title: { family: F.inter, weight: 800, size: 0.044,  track: -0.028 },
  hero:  { family: F.inter, weight: 900, size: 0.062,  track: -0.032 },
  giant: { family: F.inter, weight: 900, size: 0.095,  track: -0.04 },
  mono:  { family: "Consolas, 'JetBrains Mono', monospace", weight: 700, size: 0.021, track: -0.01 },
  badge: { family: F.inter, weight: 700, size: 0.0175, track: 0.04 },
} as const;

export const DEFAULT_CANVAS_VARIANT: "cream" | "white" = "cream";
export const DEFAULT_CANVAS_GRID: "dots" | "plus" | "none" = "dots";

// Единый фон канала на весь ролик:
// - variant="cream" (Антоны): тёплый кремовый + радиальный свет + сетка
// - variant="white" (Алиса, 09.12.2026): чистый белый #FFFFFF + серые точки как у краба (DotGrid)
export const ChannelCanvas: React.FC<{ grid?: "dots" | "plus" | "none"; variant?: "cream" | "white" }> = ({
  grid = DEFAULT_CANVAS_GRID,
  variant = DEFAULT_CANVAS_VARIANT,
}) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const driftX = Math.sin(f * 0.008) * W * 0.012;
  const driftY = Math.cos(f * 0.006) * H * 0.008;

  if (variant === "white") {
    return (
      <AbsoluteFill style={{ background: "#FFFFFF", overflow: "hidden" }}>
        {grid !== "none" && (
          <div
            style={{
              position: "absolute",
              inset: 0,
              backgroundImage: "radial-gradient(circle, rgba(20,20,30,0.16) 1.8px, transparent 2.3px)",
              backgroundSize: "27px 27px",
              backgroundPosition: `${13 + driftX * 0.35}px ${13 + driftY * 0.35}px`,
              WebkitMaskImage: "radial-gradient(ellipse 86% 76% at 50% 48%, #000 0%, rgba(0,0,0,0.58) 52%, transparent 100%)",
              maskImage: "radial-gradient(ellipse 86% 76% at 50% 48%, #000 0%, rgba(0,0,0,0.58) 52%, transparent 100%)",
            }}
          />
        )}
      </AbsoluteFill>
    );
  }

  const step = Math.round(W * 0.046);
  const plusSvg = encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${step}" height="${step}" viewBox="0 0 ${step} ${step}"><path d="M${step / 2} ${step / 2 - 4}v8M${step / 2 - 4} ${step / 2}h8" stroke="rgba(165,156,144,0.36)" stroke-width="1.3" stroke-linecap="round"/></svg>`
  );

  return (
    <AbsoluteFill style={{ background: CH.bg, overflow: "hidden" }}>
      <div
        style={{
          position: "absolute",
          inset: "-12%",
          background: `radial-gradient(ellipse 75% 55% at 50% 34%, #FAF8F4 0%, ${CH.bg} 62%, ${CH.bgWarm} 100%)`,
          transform: `translate(${driftX}px, ${driftY}px)`,
        }}
      />
      <div
        style={{
          position: "absolute",
          left: "10%",
          top: "4%",
          width: "80%",
          height: "36%",
          borderRadius: "50%",
          background: "radial-gradient(circle, rgba(217,119,87,0.085) 0%, rgba(217,119,87,0) 70%)",
          transform: `translate(${-driftX * 1.4}px, ${driftY * 1.2}px)`,
        }}
      />
      {grid !== "none" && (
        <div
          style={{
            position: "absolute",
            inset: 0,
            backgroundImage:
              grid === "plus"
                ? `url("data:image/svg+xml,${plusSvg}")`
                : `radial-gradient(circle, rgba(165,156,144,0.34) ${Math.max(1.2, W * 0.0018)}px, transparent ${Math.max(1.2, W * 0.0018)}px)`,
            backgroundSize: `${step}px ${step}px`,
            backgroundPosition: `${driftX * 0.4}px ${driftY * 0.4}px`,
            WebkitMaskImage: "radial-gradient(ellipse 84% 72% at 50% 46%, #000 32%, transparent 94%)",
            maskImage: "radial-gradient(ellipse 84% 72% at 50% 46%, #000 32%, transparent 94%)",
          }}
        />
      )}
    </AbsoluteFill>
  );
};

// Упругий spring overshoot для стикеров, плиток и значков
export const springPop = (f: number, at: number, dur = 11, overshoot = 1.45) => {
  const t = prog(f, at, dur);
  if (t <= 0) return 0;
  if (t >= 1) return 1;
  const c1 = overshoot;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + c1 * Math.pow(t - 1, 2);
};

// Тактильный белый вырубной стикер (крабы Clawd, 3D-объекты, вырезки из scripts/sticker.mjs)
export const Sticker: React.FC<{
  src: string;
  at?: number;
  x: number;
  y: number;
  w: number;
  rot?: number;
  floatAmp?: number;
  floatSpeed?: number;
  phase?: number;
  spinSpeed?: number;
  shadow?: boolean;
  opacityMul?: number;
  style?: React.CSSProperties;
}> = ({
  src,
  at = 0,
  x,
  y,
  w,
  rot = 0,
  floatAmp = 0.005,
  floatSpeed = 0.075,
  phase = 0,
  spinSpeed = 0,
  shadow = true,
  opacityMul = 1,
  style,
}) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const sc = springPop(f, at, 11, 1.38);
  const op = map(f, [at, at + 6], [0, 1], smoothOut) * opacityMul;
  const bob = Math.sin(f * floatSpeed + phase) * floatAmp * H;
  const tilt = rot + Math.sin(f * floatSpeed * 0.7 + phase) * 1.6 + f * spinSpeed;
  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H + bob,
        width: w * W,
        transform: `translate(-50%, -50%) scale(${Math.max(0.001, sc)}) rotate(${tilt}deg)`,
        opacity: op,
        filter: shadow ? `drop-shadow(0 ${H * 0.01}px ${H * 0.016}px rgba(22,22,26,0.19))` : undefined,
        pointerEvents: "none",
        ...style,
      }}
    >
      <Img src={staticFile(src)} style={{ width: "100%", height: "auto", display: "block" }} />
    </div>
  );
};

// Карточка студии (светлая или тёмная) с выразительной тенью
export const Card: React.FC<{
  at?: number;
  x?: number;
  y?: number;
  w?: number;
  dark?: boolean;
  borderless?: boolean; // v3.0: чистая карточка без обводки с глубокой мягкой тенью
  accentTop?: string;
  padX?: number;
  padY?: number;
  radius?: number;
  rot?: number;
  dyStart?: number;
  style?: React.CSSProperties;
  children: React.ReactNode;
}> = ({
  at = 0,
  x,
  y,
  w,
  dark = false,
  borderless = false,
  accentTop,
  padX = 0.042,
  padY = 0.018,
  radius = 0.026,
  rot = 0,
  dyStart = 0.022,
  style,
  children,
}) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, 10));
  const op = map(f, [at, at + 7], [0, 1], smooth);
  const dy = (1 - p) * dyStart * H;
  const sc = lerp(0.95, 1, p);
  const positioned = x !== undefined && y !== undefined;

  return (
    <div
      style={{
        position: positioned ? "absolute" : "relative",
        left: positioned ? x! * W : undefined,
        top: positioned ? y! * H : undefined,
        width: w !== undefined ? w * W : undefined,
        transform: positioned
          ? `translate(-50%, -50%) translateY(${dy}px) scale(${sc}) rotate(${rot}deg)`
          : `translateY(${dy}px) scale(${sc}) rotate(${rot}deg)`,
        opacity: op,
        background: dark ? CH.dark : CH.card,
        border: borderless ? "none" : `${Math.max(1.2, W * 0.0022)}px solid ${dark ? CH.darkBorder : CH.line}`,
        borderRadius: radius * W,
        padding: `${padY * H}px ${padX * W}px`,
        boxSizing: "border-box",
        boxShadow: borderless
          ? `0 ${H * 0.022}px ${H * 0.048}px rgba(18,20,26,${dark ? 0.34 : 0.15}), 0 ${H * 0.005}px ${H * 0.014}px rgba(18,20,26,0.07)`
          : dark
            ? `0 ${H * 0.016}px ${H * 0.034}px rgba(16,18,26,0.34), 0 2px 6px rgba(16,18,26,0.18)`
            : `0 ${H * 0.012}px ${H * 0.026}px rgba(34,28,22,0.09), 0 2px 6px rgba(34,28,22,0.05)`,
        overflow: "hidden",
        ...style,
      }}
    >
      {accentTop && (
        <div
          style={{
            position: "absolute",
            left: 0,
            right: 0,
            top: 0,
            height: Math.max(4, H * 0.0042),
            background: accentTop,
          }}
        />
      )}
      {children}
    </div>
  );
};

export type UiIconName =
  | "chat" | "x" | "check" | "trophy" | "clock" | "compass" | "wrench" | "shield"
  | "sparkle" | "terminal" | "gitBranch" | "star" | "send" | "zap" | "layers"
  | "code" | "rocket" | "link" | "cpu" | "lock" | "search" | "book" | "settings" | "copy" | "edit";

export const UiIcon: React.FC<{
  name: UiIconName;
  size?: number;
  color?: string;
  strokeWidth?: number;
  fill?: string;
  style?: React.CSSProperties;
}> = ({ name, size = 28, color = "currentColor", strokeWidth = 2.2, fill = "none", style }) => {
  const common = {
    viewBox: "0 0 24 24",
    width: size,
    height: size,
    fill,
    stroke: color,
    strokeWidth,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    style: { display: "block", flexShrink: 0, ...style },
  };
  switch (name) {
    case "chat": return <svg {...common}><path d="M21 11.5a8.38 8.38 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.38 8.38 0 0 1-3.8-.9L3 21l1.9-5.7a8.38 8.38 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.38 8.38 0 0 1 3.8-.9h.5a8.48 8.48 0 0 1 8 8v.5z" /></svg>;
    case "x": return <svg {...common}><line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" /></svg>;
    case "check": return <svg {...common}><polyline points="20 6 9 17 4 12" /></svg>;
    case "trophy": return <svg {...common}><path d="M6 9H4.5a2.5 2.5 0 0 1 0-5H6" /><path d="M18 9h1.5a2.5 2.5 0 0 0 0-5H18" /><path d="M4 22h16" /><path d="M10 14.66V17c0 .55-.47.98-.97 1.21C7.85 18.75 7 20.24 7 22" /><path d="M14 14.66V17c0 .55.47.98.97 1.21C16.15 18.75 17 20.24 17 22" /><path d="M18 2H6v7a6 6 0 0 0 12 0V2Z" /></svg>;
    case "clock": return <svg {...common}><circle cx="12" cy="12" r="10" /><polyline points="12 6 12 12 16 14" /></svg>;
    case "compass": return <svg {...common}><circle cx="12" cy="12" r="10" /><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" /></svg>;
    case "wrench": return <svg {...common}><path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" /></svg>;
    case "shield": return <svg {...common}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /><polyline points="9 12 11 14 15 10" /></svg>;
    case "sparkle": return <svg {...common} fill={color} stroke="none"><path d="M12 1.5C13 8.2 15.8 11 22.5 12C15.8 13 13 15.8 12 22.5C11 15.8 8.2 13 1.5 12C8.2 11 11 8.2 12 1.5Z" /></svg>;
    case "terminal": return <svg {...common}><polyline points="4 17 10 11 4 5" /><line x1="12" y1="19" x2="20" y2="19" /></svg>;
    case "gitBranch": return <svg {...common}><line x1="6" y1="3" x2="6" y2="15" /><circle cx="18" cy="6" r="3" /><circle cx="6" cy="18" r="3" /><path d="M18 9a9 9 0 0 1-9 9" /></svg>;
    case "star": return <svg {...common} fill={fill !== "none" ? fill : color} stroke={color}><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" /></svg>;
    case "send": return <svg {...common}><line x1="22" y1="2" x2="11" y2="13" /><polygon points="22 2 15 22 11 13 2 9 22 2" /></svg>;
    case "zap": return <svg {...common}><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" /></svg>;
    case "layers": return <svg {...common}><polygon points="12 2 2 7 12 12 22 7 12 2" /><polyline points="2 17 12 22 22 17" /><polyline points="2 12 12 17 22 12" /></svg>;
    case "code": return <svg {...common}><polyline points="16 18 22 12 16 6" /><polyline points="8 6 2 12 8 18" /></svg>;
    case "rocket": return <svg {...common}><path d="M4.5 16.5c-1.5 1.26-2 5-2 5s3.74-.5 5-2c.71-.84.7-2.13-.09-2.91a2.18 2.18 0 0 0-2.91-.09z" /><path d="m12 15-3-3a22 22 0 0 1 2-3.95A12.88 12.88 0 0 1 22 2c0 2.72-.78 7.5-6 11a22.35 22.35 0 0 1-4 2z" /><path d="M9 12H4s.55-3.03 2-4c1.62-1.08 5 0 5 0" /><path d="M12 15v5s3.03-.55 4-2c1.08-1.62 0-5 0-5" /></svg>;
    case "link": return <svg {...common}><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" /><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" /></svg>;
    case "cpu": return <svg {...common}><rect x="4" y="4" width="16" height="16" rx="2" /><rect x="9" y="9" width="6" height="6" /><path d="M15 2v2M15 20v2M2 15h2M2 9h2M20 15h2M20 9h2M9 2v2M9 20v2" /></svg>;
    case "lock": return <svg {...common}><rect x="3" y="11" width="18" height="11" rx="2" /><path d="M7 11V7a5 5 0 0 1 10 0v4" /></svg>;
    case "search": return <svg {...common}><circle cx="11" cy="11" r="8" /><line x1="21" y1="21" x2="16.65" y2="16.65" /></svg>;
    case "book": return <svg {...common}><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" /></svg>;
    case "settings": return <svg {...common}><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" /></svg>;
    case "copy": return <svg {...common}><rect x="9" y="9" width="13" height="13" rx="2" /><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" /></svg>;
    case "edit": return <svg {...common}><path d="M12 20h9" /><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z" /></svg>;
  }
};

export const CoralBrush: React.FC<{ at: number; width: number; color?: string }> = ({ at, width, color = CH.coral }) => {
  const f = useCurrentFrame();
  const p = easeOut(prog(f, at, 11));
  return (
    <svg viewBox="0 0 240 22" width={width} height={width * 0.095} style={{ display: "block", marginTop: -width * 0.025, overflow: "visible" }}>
      <path d="M4 14 C 58 6, 178 4, 236 12" fill="none" stroke={color} strokeWidth="6.5" strokeLinecap="round" strokeDasharray="245" strokeDashoffset={245 * (1 - p)} opacity={p > 0.01 ? 0.92 : 0} />
    </svg>
  );
};

export const RuCounter: React.FC<{
  from: number; to: number; at: number; dur?: number; prefix?: string; suffix?: string; size: number; color: string; style?: React.CSSProperties;
}> = ({ from, to, at, dur = 18, prefix = "", suffix = "", size, color, style }) => {
  const f = useCurrentFrame();
  const { height: H } = useVideoConfig();
  const p = prog(f, at, dur);
  const q = p < 0.8 ? (p / 0.8) * 0.92 : 0.92 + easeOut((p - 0.8) / 0.2) * 0.08;
  const val = Math.round(lerp(from, to, q));
  const formatted = val.toString().replace(/\B(?=(\d{3})+(?!\d))/g, "\u2009");
  const op = map(f, [at - 2, at + 4], [0, 1], smoothOut);
  return (
    <span style={{ fontFamily: F.inter, fontWeight: 900, fontSize: size * H, letterSpacing: "-0.04em", lineHeight: 0.95, color, fontVariantNumeric: "tabular-nums", opacity: op, display: "inline-block", whiteSpace: "nowrap", ...style }}>
      {prefix}{formatted}{suffix}
    </span>
  );
};
