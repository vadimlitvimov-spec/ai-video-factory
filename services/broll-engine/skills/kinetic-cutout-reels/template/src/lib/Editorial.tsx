// v4.0 — Редакционная типографика, активный краб Clawd и типографические приёмы @pronin.media:
// v3.0: EditorialPhrase (+ dark mode), LoopArrow, ClawdTrack, ClawdTree
// v4.0: FigmaBox, InlineHeadline, ArcText, CascadeSubtitles, HandAnnotation
import React from "react";
import { Img, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { easeOut, lerp, map, prog, smooth, smoothOut } from "./anim";
import { BrandIcon, BrandName } from "./BrandIcons";
import { CH, FONT, springPop, UiIcon, UiIconName } from "./ChannelTheme";
import { PanoramaTrack } from "./Transitions";

// ── 1. EditorialPhrase (v3.0 + dark/blueMarker/figmaBox v4.0) ───────────────
export type EdWord = {
  text: string;
  at: number;
  tone?: "light" | "bold" | "italic" | "accent" | "marker" | "coralMarker" | "blueMarker" | "whiteMarker" | "figma";
  sizeMul?: number;
};

export const EditorialPhrase: React.FC<{
  lines: EdWord[][];
  x?: number;
  y: number;
  w?: number;
  baseSize?: number;
  align?: "center" | "left";
  dark?: boolean; // true на тёмных мирах (obsidian/crimson/emerald/royal)
}> = ({ lines, x = 0.5, y, w = 0.88, baseSize = 0.032, align = "center", dark = false }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();

  return (
    <div
      style={{
        position: "absolute",
        left: x * W - (w * W) / 2,
        top: y * H,
        width: w * W,
        display: "flex",
        flexDirection: "column",
        alignItems: align === "center" ? "center" : "flex-start",
        gap: H * 0.008,
      }}
    >
      {lines.map((line, li) => (
        <div
          key={li}
          style={{
            display: "flex",
            flexWrap: "wrap",
            justifyContent: align === "center" ? "center" : "flex-start",
            alignItems: "baseline",
            gap: `${H * baseSize * 0.26}px`,
            lineHeight: 1.14,
          }}
        >
          {line.map((word, wi) => {
            const p = smoothOut(prog(f, word.at - 3, 9));
            const op = map(f, [word.at - 3, word.at + 4], [0, 1], smooth);
            const dy = (1 - p) * H * 0.009;
            const blur = (1 - p) * 5;
            const tone = word.tone ?? "light";
            const fs = H * baseSize * (word.sizeMul ?? (tone === "bold" || tone === "accent" ? 1.12 : 1.0));
            const isMarker = tone === "marker" || tone === "coralMarker" || tone === "blueMarker" || tone === "whiteMarker";
            const bg =
              tone === "coralMarker"
                ? CH.accent
                : tone === "blueMarker"
                  ? "#2563EB"
                  : tone === "whiteMarker"
                    ? "#FFFFFF"
                    : CH.dark;
            const markerFg = tone === "whiteMarker" ? CH.ink : "#FFFFFF";

            const textStyle: React.CSSProperties = {
              fontFamily: FONT.title.family,
              fontWeight: tone === "light" ? 500 : tone === "italic" ? 600 : 800,
              fontStyle: tone === "italic" ? "italic" : "normal",
              fontSize: fs,
              letterSpacing: tone === "light" ? "-0.015em" : "-0.028em",
              color: isMarker
                ? markerFg
                : tone === "accent"
                  ? dark
                    ? CH.coral
                    : CH.accent
                  : tone === "light"
                    ? dark
                      ? "rgba(255,255,255,0.72)"
                      : CH.ink2
                    : dark
                      ? "#FFFFFF"
                      : CH.ink,
              whiteSpace: "nowrap",
            };

            if (tone === "figma") {
              return (
                <FigmaBox key={wi} at={word.at} dark={dark}>
                  <span style={{ ...textStyle, fontWeight: 800, color: dark ? "#FFFFFF" : CH.ink }}>{word.text}</span>
                </FigmaBox>
              );
            }

            if (isMarker) {
              const mp = easeOut(prog(f, word.at - 2, 8));
              return (
                <span
                  key={wi}
                  style={{
                    position: "relative",
                    display: "inline-block",
                    padding: "0.06em 0.26em",
                    borderRadius: "0.14em",
                    opacity: op,
                    transform: `translateY(${dy}px)`,
                  }}
                >
                  <span
                    style={{
                      position: "absolute",
                      inset: 0,
                      background: bg,
                      borderRadius: "0.14em",
                      transform: `scaleX(${mp})`,
                      transformOrigin: "0 50%",
                    }}
                  />
                  <span style={{ position: "relative", ...textStyle }}>{word.text}</span>
                </span>
              );
            }

            return (
              <span
                key={wi}
                style={{
                  ...textStyle,
                  display: "inline-block",
                  opacity: op,
                  transform: `translateY(${dy}px)`,
                  filter: blur > 0.2 ? `blur(${blur}px)` : undefined,
                }}
              >
                {word.text}
              </span>
            );
          })}
        </div>
      ))}
    </div>
  );
};

// ── 2. FigmaBox (v4.0 — @pronin.media #05 00:02, #28 00:04) ─────────────────
// Синяя рамка выделения Figma с 4 квадратными ручками по углам вокруг ключевого слова
export const FigmaBox: React.FC<{
  at?: number;
  color?: string;
  dark?: boolean;
  children: React.ReactNode;
}> = ({ at = 0, color = "#2F80ED", dark = true, children }) => {
  const f = useCurrentFrame();
  const sc = Math.max(0.001, springPop(f, at, 10, 1.3));
  const op = map(f, [at, at + 4], [0, 1], smooth);
  const h = 8;
  const handle = (pos: React.CSSProperties) => (
    <span
      style={{
        position: "absolute",
        width: h,
        height: h,
        background: "#FFFFFF",
        border: `2px solid ${color}`,
        borderRadius: 1.5,
        boxSizing: "border-box",
        ...pos,
      }}
    />
  );

  return (
    <span
      style={{
        position: "relative",
        display: "inline-block",
        padding: "0.05em 0.22em",
        background: `${color}${dark ? "3D" : "24"}`,
        border: `2px solid ${color}`,
        transform: `scale(${sc})`,
        opacity: op,
      }}
    >
      {handle({ left: -h / 2, top: -h / 2 })}
      {handle({ right: -h / 2, top: -h / 2 })}
      {handle({ left: -h / 2, bottom: -h / 2 })}
      {handle({ right: -h / 2, bottom: -h / 2 })}
      <span style={{ position: "relative" }}>{children}</span>
    </span>
  );
};

// ── 3. InlineHeadline (v4.0 — @pronin.media #05, #09, #14, #26–#29) ─────────
// Чистый строчный (lowercase) заголовок со встроенными иконками/брендами/стикерами прямо внутри строки
export type InlineToken =
  | { type: "text"; text: string; muted?: boolean; bold?: boolean; figma?: boolean; accent?: string }
  | { type: "brand"; name: BrandName; color?: string; bg?: string }
  | { type: "icon"; name: UiIconName; color?: string; bg?: string }
  | { type: "sticker"; src: string }
  | { type: "pill"; text: string; bg?: string; fg?: string; brand?: BrandName };

export const InlineHeadline: React.FC<{
  at?: number;
  x?: number;
  y: number;
  w?: number;
  tokens: InlineToken[];
  subtitle?: string;
  size?: number; // доля H (по умолчанию 0.035)
  dark?: boolean;
}> = ({ at = 0, x = 0.5, y, w = 0.9, tokens, subtitle, size = 0.035, dark = true }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const fs = H * size;
  const p = smoothOut(prog(f, at, 10));
  const op = map(f, [at, at + 6], [0, 1], smooth);

  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        width: w * W,
        transform: `translate(-50%, -50%) translateY(${(1 - p) * H * 0.016}px)`,
        opacity: op,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: H * 0.012,
      }}
    >
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          justifyContent: "center",
          alignItems: "center",
          gap: `${fs * 0.24}px`,
          lineHeight: 1.15,
        }}
      >
        {tokens.map((tok, i) => {
          const itemAt = at + i * 2;
          const sc = Math.max(0.001, springPop(f, itemAt, 9, 1.32));
          if (tok.type === "text") {
            const inner = (
              <span
                style={{
                  fontFamily: FONT.title.family,
                  fontWeight: tok.bold === false ? 500 : 800,
                  fontSize: fs,
                  letterSpacing: "-0.028em",
                  color: tok.accent ?? (tok.muted ? (dark ? "rgba(255,255,255,0.45)" : CH.muted) : dark ? "#FFFFFF" : CH.ink),
                  whiteSpace: "nowrap",
                }}
              >
                {tok.text}
              </span>
            );
            return tok.figma ? (
              <FigmaBox key={i} at={itemAt + 2} dark={dark}>
                {inner}
              </FigmaBox>
            ) : (
              <span key={i}>{inner}</span>
            );
          }
          if (tok.type === "brand") {
            return (
              <span
                key={i}
                style={{
                  width: fs * 1.12,
                  height: fs * 1.12,
                  borderRadius: fs * 0.28,
                  background: tok.bg ?? (dark ? "rgba(255,255,255,0.12)" : "#FFFFFF"),
                  border: `1.5px solid ${dark ? "rgba(255,255,255,0.22)" : CH.line}`,
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  transform: `scale(${sc})`,
                  boxShadow: "0 6px 16px rgba(0,0,0,0.18)",
                }}
              >
                <BrandIcon name={tok.name} size={fs * 0.66} color={tok.color ?? (dark ? "#FFFFFF" : CH.ink)} />
              </span>
            );
          }
          if (tok.type === "icon") {
            return (
              <span
                key={i}
                style={{
                  width: fs * 1.12,
                  height: fs * 1.12,
                  borderRadius: "50%",
                  background: tok.bg ?? CH.accent,
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  transform: `scale(${sc})`,
                  boxShadow: "0 6px 16px rgba(0,0,0,0.2)",
                }}
              >
                <UiIcon name={tok.name} size={fs * 0.62} color={tok.color ?? "#FFFFFF"} strokeWidth={2.4} />
              </span>
            );
          }
          if (tok.type === "sticker") {
            return (
              <span key={i} style={{ display: "inline-flex", alignItems: "center", transform: `scale(${sc})` }}>
                <Img
                  src={staticFile(tok.src)}
                  style={{ height: fs * 1.32, width: "auto", display: "block", filter: "drop-shadow(0 6px 12px rgba(0,0,0,0.22))" }}
                />
              </span>
            );
          }
          return (
            <span
              key={i}
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: fs * 0.18,
                padding: `${fs * 0.12}px ${fs * 0.34}px`,
                borderRadius: 999,
                background: tok.bg ?? (dark ? "rgba(255,255,255,0.16)" : CH.dark),
                border: dark ? "1px solid rgba(255,255,255,0.28)" : "none",
                color: tok.fg ?? "#FFFFFF",
                fontFamily: FONT.title.family,
                fontWeight: 800,
                fontSize: fs * 0.88,
                transform: `scale(${sc})`,
                whiteSpace: "nowrap",
              }}
            >
              {tok.brand && <BrandIcon name={tok.brand} size={fs * 0.56} color={tok.fg ?? "#FFFFFF"} />}
              {tok.text}
            </span>
          );
        })}
      </div>

      {subtitle && (
        <div
          style={{
            fontFamily: FONT.sub.family,
            fontWeight: 500,
            fontSize: fs * 0.52,
            color: dark ? "rgba(255,255,255,0.58)" : CH.muted,
            textAlign: "center",
            lineHeight: 1.3,
            opacity: map(f, [at + 5, at + 12], [0, 1], smooth),
          }}
        >
          {subtitle}
        </div>
      )}
    </div>
  );
};

// ── 4. ArcText (v4.0 — @pronin.media #07 00:00, #20 00:00) ──────────────────
// Изогнутый текст по дуге окружности вокруг центрального объекта/бейджа
export const ArcText: React.FC<{
  text: string;
  at?: number;
  x?: number;
  y?: number;
  radius?: number; // доля W
  color?: string;
  size?: number; // доля H
  id?: string;
}> = ({ text, at = 0, x = 0.5, y = 0.44, radius = 0.24, color = "#FFFFFF", size = 0.022, id = "arc-path" }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const r = radius * W;
  const cx = x * W;
  const cy = y * H;
  const op = map(f, [at, at + 8], [0, 1], smooth);
  const d = `M ${cx - r},${cy} A ${r},${r} 0 1,1 ${cx + r},${cy}`;

  return (
    <svg
      width={W}
      height={H}
      viewBox={`0 0 ${W} ${H}`}
      style={{ position: "absolute", inset: 0, opacity: op, pointerEvents: "none" }}
    >
      <defs>
        <path id={id} d={d} />
      </defs>
      <text
        fill={color}
        fontFamily={FONT.title.family}
        fontWeight={800}
        fontSize={H * size}
        letterSpacing="0.02em"
      >
        <textPath href={`#${id}`} startOffset="50%" textAnchor="middle">
          {text}
        </textPath>
      </text>
    </svg>
  );
};

// ── 5. CascadeSubtitles (v4.0 — @pronin.media #07 00:11–00:34) ──────────────
// Каскадный 3-строчный затухающий субтитр в верхнем левом углу (не закрывает витрину сайтов!)
export const CascadeSubtitles: React.FC<{
  lines: { at: number; text: string }[];
  x?: number;
  y?: number;
  dark?: boolean;
}> = ({ lines, x = 0.08, y = 0.06, dark = true }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const activeIdx = lines.reduce((acc, l, i) => (f >= l.at ? i : acc), -1);
  if (activeIdx < 0) return null;
  const visible = lines.slice(Math.max(0, activeIdx - 2), activeIdx + 1);

  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        width: W * 0.78,
        display: "flex",
        flexDirection: "column",
        gap: 3,
        pointerEvents: "none",
      }}
    >
      {visible.map((l, idx) => {
        const isCurrent = idx === visible.length - 1;
        const age = visible.length - 1 - idx;
        const op = isCurrent ? map(f, [l.at, l.at + 4], [0, 1], smooth) : age === 1 ? 0.36 : 0.16;
        return (
          <div
            key={l.at}
            style={{
              fontFamily: FONT.title.family,
              fontWeight: isCurrent ? 800 : 600,
              fontSize: H * (isCurrent ? 0.022 : 0.018),
              color: dark ? "#FFFFFF" : CH.ink,
              opacity: op,
              lineHeight: 1.18,
            }}
          >
            {l.text}
          </div>
        );
      })}
    </div>
  );
};

// ── 6. HandAnnotation (v4.0 — @pronin.media #04, #11, #13, #25) ─────────────
// Рукописные красные пометки: небрежный овал, диагональное перечёркивание или едкая ремарка
export const HandAnnotation: React.FC<{
  kind: "oval" | "slash" | "underline" | "note";
  at: number;
  x: number;
  y: number;
  w?: number;
  h?: number;
  text?: string;
  color?: string;
}> = ({ kind, at, x, y, w = 0.56, h = 0.12, text, color = "#EF4444" }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = easeOut(prog(f, at, 12));
  if (p <= 0.01) return null;

  if (kind === "note") {
    return (
      <div
        style={{
          position: "absolute",
          left: x * W,
          top: y * H,
          transform: `translate(-50%, -50%) rotate(-5deg) scale(${lerp(0.9, 1, p)})`,
          opacity: p,
          fontFamily: "'Segoe Script', Georgia, cursive",
          fontWeight: 700,
          fontStyle: "italic",
          fontSize: H * 0.025,
          color,
          whiteSpace: "nowrap",
          pointerEvents: "none",
        }}
      >
        {text}
      </div>
    );
  }

  const bw = w * W;
  const bh = h * H;
  const pathD =
    kind === "oval"
      ? `M ${bw * 0.14} ${bh * 0.25} C ${bw * 0.35} ${-bh * 0.05}, ${bw * 0.92} ${bh * 0.04}, ${bw * 0.94} ${bh * 0.52} C ${bw * 0.96} ${bh * 0.96}, ${bw * 0.22} ${bh * 1.02}, ${bw * 0.07} ${bh * 0.62} C ${bw * 0.02} ${bh * 0.32}, ${bw * 0.22} ${bh * 0.14}, ${bw * 0.44} ${bh * 0.16}`
      : kind === "slash"
        ? `M ${bw * 0.04} ${bh * 0.88} Q ${bw * 0.5} ${bh * 0.44} ${bw * 0.96} ${bh * 0.1}`
        : `M ${bw * 0.03} ${bh * 0.6} Q ${bw * 0.3} ${bh * 0.35} ${bw * 0.55} ${bh * 0.62} T ${bw * 0.97} ${bh * 0.5}`;

  return (
    <svg
      width={bw}
      height={bh}
      viewBox={`0 0 ${bw} ${bh}`}
      style={{
        position: "absolute",
        left: x * W - bw / 2,
        top: y * H - bh / 2,
        overflow: "visible",
        pointerEvents: "none",
      }}
    >
      <path
        d={pathD}
        fill="none"
        stroke={color}
        strokeWidth={Math.max(4, W * 0.0065)}
        strokeLinecap="round"
        strokeDasharray={bw * 3.2}
        strokeDashoffset={(1 - p) * bw * 3.2}
      />
    </svg>
  );
};

// ── 7. LoopArrow (v3.0) ─────────────────────────────────────────────────────
export const LoopArrow: React.FC<{
  at: number;
  dur?: number;
  d?: string;
  tip?: [number, number];
  tipRot?: number;
  color?: string;
}> = ({
  at,
  dur = 16,
  d = "M 540 720 C 390 790, 440 940, 540 1000",
  tip = [540, 1008],
  tipRot = 90,
  color = CH.ink,
}) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = easeOut(prog(f, at, dur));
  if (p <= 0.01) return null;

  return (
    <svg viewBox="0 0 1080 1920" style={{ position: "absolute", inset: 0, width: W, height: H, pointerEvents: "none" }}>
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth="4.5"
        strokeLinecap="round"
        strokeDasharray="10 12"
        strokeDashoffset={(1 - p) * 220}
        opacity={p * 0.82}
      />
      {p > 0.8 && (
        <path
          d="M -12 -10 L 6 0 L -12 10"
          fill="none"
          stroke={color}
          strokeWidth="4.5"
          strokeLinecap="round"
          strokeLinejoin="round"
          transform={`translate(${tip[0]}, ${tip[1]}) rotate(${tipRot})`}
          opacity={map(p, [0.8, 1], [0, 1])}
        />
      )}
    </svg>
  );
};

// ── 8. ClawdTrack (v3.0) ────────────────────────────────────────────────────
export type ClawdRoleStop = {
  at: number;
  title: string;
  desc: string;
  accentWord?: string;
  sticker?: string;
};

export const ClawdTrack: React.FC<{
  roles: ClawdRoleStop[];
  y?: number;
}> = ({ roles, y = 0.44 }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const stops = roles.map((r, i) => ({ at: r.at, x: i, dur: 14 }));

  return (
    <PanoramaTrack stops={stops}>
      <div
        style={{
          position: "absolute",
          left: W * 0.5,
          top: y * H,
          width: Math.max(1, roles.length - 1) * W,
          height: 3,
          background: CH.faint,
        }}
      />
      {roles.map((r, i) => {
        const bob = Math.sin(f * 0.08 + i) * 6;
        const textOp = map(f, [r.at + 4, r.at + 12], [0, 1], smooth);
        const sticker = r.sticker ?? "assets/stickers/superhero_sticker.png";
        return (
          <div key={i} style={{ position: "absolute", left: i * W, top: 0, width: W, height: H }}>
            <div
              style={{
                position: "absolute",
                left: W * 0.68,
                top: y * H + H * 0.04,
                width: W * 0.56,
                transform: "translate(-50%, -50%)",
                opacity: 0.08,
                filter: "grayscale(1)",
                pointerEvents: "none",
              }}
            >
              <Img src={staticFile(sticker)} style={{ width: "100%", height: "auto" }} />
            </div>

            <div
              style={{
                position: "absolute",
                left: W * 0.5,
                top: y * H - H * 0.14,
                transform: "translate(-50%, -50%)",
                fontFamily: FONT.title.family,
                fontWeight: 800,
                fontSize: H * 0.036,
                color: CH.ink,
                whiteSpace: "nowrap",
                opacity: textOp,
              }}
            >
              {r.title}
            </div>

            <div
              style={{
                position: "absolute",
                left: W * 0.5,
                top: y * H + bob,
                width: W * 0.28,
                transform: `translate(-50%, -50%) scale(${Math.max(0.001, springPop(f, r.at, 11, 1.32))})`,
                filter: `drop-shadow(0 ${H * 0.014}px ${H * 0.024}px rgba(22,22,26,0.18))`,
              }}
            >
              <Img src={staticFile(sticker)} style={{ width: "100%", height: "auto", display: "block" }} />
            </div>

            <div
              style={{
                position: "absolute",
                left: W * 0.5,
                top: y * H + H * 0.145,
                width: W * 0.78,
                transform: "translate(-50%, -50%)",
                textAlign: "center",
                fontFamily: FONT.lead.family,
                fontWeight: 600,
                fontSize: H * 0.028,
                color: CH.ink2,
                lineHeight: 1.28,
                opacity: textOp,
              }}
            >
              {r.desc}
              {r.accentWord && (
                <div style={{ fontWeight: 900, fontSize: H * 0.04, color: CH.accent, marginTop: 6 }}>{r.accentWord}</div>
              )}
            </div>
          </div>
        );
      })}
    </PanoramaTrack>
  );
};

// ── 9. ClawdTree (v3.0) ─────────────────────────────────────────────────────
export const ClawdTree: React.FC<{
  sticker?: string;
  at?: number;
  x?: number;
  y?: number;
  branches: { side: "left" | "right"; label: string; icon: UiIconName; color?: string; at: number }[];
}> = ({ sticker = "assets/stickers/detective_sticker.png", at = 0, x = 0.5, y = 0.2, branches }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const cx = x * 1080;
  const startY = (y + 0.085) * 1920;
  const stepY = 175;
  const lastY = startY + branches.length * stepY;
  const trunkP = easeOut(prog(f, at + 4, Math.max(18, branches.length * 14)));

  return (
    <div style={{ position: "absolute", inset: 0, pointerEvents: "none" }}>
      <svg viewBox="0 0 1080 1920" style={{ position: "absolute", inset: 0, width: W, height: H }}>
        <path
          d={`M ${cx} ${startY} L ${cx} ${lastY}`}
          fill="none"
          stroke={CH.ink}
          strokeWidth="4"
          strokeLinecap="round"
          pathLength={1}
          strokeDasharray={1}
          strokeDashoffset={1 - trunkP}
        />
        {branches.map((b, i) => {
          const by = startY + (i + 1) * stepY;
          const bx = b.side === "left" ? cx - 155 : cx + 155;
          const bp = easeOut(prog(f, b.at, 10));
          return (
            <path
              key={i}
              d={`M ${cx} ${by} L ${bx} ${by}`}
              fill="none"
              stroke={CH.ink}
              strokeWidth="4"
              strokeLinecap="round"
              pathLength={1}
              strokeDasharray={1}
              strokeDashoffset={1 - bp}
            />
          );
        })}
      </svg>

      <div
        style={{
          position: "absolute",
          left: x * W,
          top: y * H,
          width: W * 0.24,
          transform: `translate(-50%, -50%) scale(${Math.max(0.001, springPop(f, at, 11, 1.35))})`,
          filter: `drop-shadow(0 ${H * 0.012}px ${H * 0.022}px rgba(22,22,26,0.18))`,
        }}
      >
        <Img src={staticFile(sticker)} style={{ width: "100%", height: "auto", display: "block" }} />
      </div>

      {branches.map((b, i) => {
        const by = (startY + (i + 1) * stepY) / 1920;
        const bx = b.side === "left" ? x - 0.24 : x + 0.24;
        const sc = Math.max(0.001, springPop(f, b.at + 3, 10, 1.35));
        const col = b.color ?? CH.accent;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: bx * W,
              top: by * H,
              transform: `translate(-50%, -50%) scale(${sc})`,
              opacity: map(f, [b.at + 2, b.at + 8], [0, 1], smooth),
              background: "#FFFFFF",
              borderRadius: W * 0.028,
              padding: `${H * 0.012}px ${W * 0.036}px`,
              boxShadow: `0 ${H * 0.012}px ${H * 0.028}px rgba(22,22,26,0.14)`,
              display: "flex",
              alignItems: "center",
              gap: 10,
              whiteSpace: "nowrap",
            }}
          >
            <UiIcon name={b.icon} size={W * 0.052} color={col} strokeWidth={2.4} />
            <span style={{ fontFamily: FONT.title.family, fontWeight: 800, fontSize: H * 0.022, color: CH.ink }}>{b.label}</span>
          </div>
        );
      })}
    </div>
  );
};
