// v6.0 — Чистая техника для живых видео-примеров (<OffthreadVideo>), реальных скринов GitHub/сайтов и настоящих логотипов проектов.
// Никаких шаблонных «сюжетных карточек» — только честная техническая база для авторских сцен!
import React from "react";
import { Img, OffthreadVideo, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { easeOut, lerp, map, prog, smooth, smoothOut } from "./anim";
import { CH, FONT, springPop } from "./ChannelTheme";

// ── 1. ProjectLogo — настоящий логотип проекта (PNG/SVG из сборщика или скачанный) ──
export const ProjectLogo: React.FC<{
  src: string;
  size?: number; // доля W, по умолчанию 0.13
  at?: number;
  x?: number;
  y?: number;
  rot?: number;
  tile?: boolean; // белая тактильная плитка под иконкой
  bg?: string;
  style?: React.CSSProperties;
}> = ({ src, size = 0.13, at = 0, x, y, rot = 0, tile = true, bg = CH.card, style }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const sc = Math.max(0.001, springPop(f, at, 11, 1.38));
  const op = map(f, [at, at + 5], [0, 1], smooth);
  const px = size * W;
  const positioned = x !== undefined && y !== undefined;

  return (
    <div
      style={{
        ...(positioned
          ? {
              position: "absolute",
              left: x * W,
              top: y * H,
              transform: `translate(-50%, -50%) scale(${sc}) rotate(${rot}deg)`,
            }
          : {
              transform: `scale(${sc}) rotate(${rot}deg)`,
            }),
        width: px,
        height: px,
        borderRadius: tile ? px * 0.24 : 0,
        background: tile ? bg : "transparent",
        border: tile ? `1.5px solid ${CH.line}` : "none",
        boxShadow: tile ? `0 ${H * 0.01}px ${H * 0.024}px rgba(22,22,26,0.12)` : undefined,
        display: positioned ? "flex" : "inline-flex",
        alignItems: "center",
        justifyContent: "center",
        padding: tile ? px * 0.14 : 0,
        boxSizing: "border-box",
        opacity: op,
        overflow: "hidden",
        flexShrink: 0,
        ...style,
      }}
    >
      <Img src={staticFile(src)} style={{ width: "100%", height: "100%", objectFit: "contain", display: "block" }} />
    </div>
  );
};

// ── 2. RealVideoClip — настоящий видео-пример продукта/анимации от сборщика цеха ──
export const RealVideoClip: React.FC<{
  src: string; // путь в public/, напр. "collected/clips/blender-mcp-bike.mp4"
  at?: number;
  x?: number;
  y?: number;
  w?: number; // доля W (по умолчанию 0.88)
  h?: number; // доля H (по умолчанию 0.36; если не задан — по пропорции 16:9)
  startFrom?: number; // с какого кадра исходного видео начать (30fps)
  playbackRate?: number;
  zoomFrom?: number;
  zoomTo?: number;
  zoomDur?: number;
  label?: string; // короткая плашка сверху (название проекта)
  badge?: string; // напр. "Живой пример" / "Blender MCP"
  logoSrc?: string; // путь к настоящему логотипу проекта в public/
  rot?: number;
  fit?: "cover" | "contain";
}> = ({
  src,
  at = 0,
  x = 0.5,
  y = 0.44,
  w = 0.88,
  h,
  startFrom = 0,
  playbackRate = 1.0,
  zoomFrom = 1.0,
  zoomTo = 1.04,
  zoomDur = 90,
  label,
  badge,
  logoSrc,
  rot = 0,
  fit = "cover",
}) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, 12));
  const op = map(f, [at, at + 6], [0, 1], smooth);
  const zoom = lerp(zoomFrom, zoomTo, smooth(prog(f, at, zoomDur)));
  const boxW = w * W;
  const boxH = h ? h * H : boxW * (9 / 16);
  const livePulse = 0.55 + Math.sin(f * 0.25) * 0.45;

  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        width: boxW,
        transform: `translate(-50%, -50%) translateY(${(1 - p) * H * 0.022}px) scale(${lerp(0.94, 1, p)}) rotate(${rot}deg)`,
        opacity: op,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: H * 0.012,
      }}
    >
      {(label || logoSrc || badge) && (
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: W * 0.02,
            padding: `${H * 0.007}px ${W * 0.034}px`,
            borderRadius: 999,
            background: CH.card,
            border: `1.5px solid ${CH.line}`,
            boxShadow: `0 ${H * 0.006}px ${H * 0.018}px rgba(22,22,26,0.09)`,
          }}
        >
          {logoSrc && (
            <Img
              src={staticFile(logoSrc)}
              style={{ width: H * 0.024, height: H * 0.024, objectFit: "contain", borderRadius: 5, display: "block" }}
            />
          )}
          {label && (
            <span style={{ fontFamily: FONT.title.family, fontWeight: 800, fontSize: H * 0.02, color: CH.ink, letterSpacing: "-0.02em" }}>
              {label}
            </span>
          )}
          {badge && (
            <span
              style={{
                display: "inline-flex",
                alignItems: "center",
                gap: 6,
                padding: `${H * 0.0025}px ${W * 0.018}px`,
                borderRadius: 999,
                background: CH.coralSoft,
                color: CH.accent,
                fontFamily: FONT.mono.family,
                fontWeight: 800,
                fontSize: H * 0.014,
              }}
            >
              <span style={{ width: 7, height: 7, borderRadius: "50%", background: CH.accent, opacity: livePulse }} />
              {badge}
            </span>
          )}
        </div>
      )}

      <div
        style={{
          position: "relative",
          width: boxW,
          height: boxH,
          borderRadius: W * 0.034,
          overflow: "hidden",
          background: "#0F1115",
          border: `2px solid rgba(22,22,26,0.14)`,
          boxShadow: `0 ${H * 0.022}px ${H * 0.048}px rgba(22,22,26,0.2)`,
        }}
      >
        <OffthreadVideo
          src={staticFile(src)}
          muted
          startFrom={startFrom}
          playbackRate={playbackRate}
          style={{
            width: "100%",
            height: "100%",
            objectFit: fit,
            transform: `scale(${zoom})`,
          }}
        />
      </div>
    </div>
  );
};

// ── 3. TextHighlight — пастельный маркер поверх реальных цифр/фраз на скрине ──
export const TextHighlight: React.FC<{
  at?: number;
  dur?: number;
  left: string;
  top: string;
  width: string;
  height: string;
  color?: string;
}> = ({ at = 12, dur = 14, left, top, width, height, color = "rgba(255, 214, 70, 0.52)" }) => {
  const f = useCurrentFrame();
  const p = easeOut(prog(f, at, dur));
  return (
    <div
      style={{
        position: "absolute",
        left,
        top,
        width,
        height,
        borderRadius: 6,
        background: color,
        transform: `scaleX(${p})`,
        transformOrigin: "0 50%",
        mixBlendMode: "multiply",
        pointerEvents: "none",
      }}
    />
  );
};

// ── 4. RealPagePan — живой проезд/зум камеры по настоящему скрину GitHub, документации или сайта ──
export const RealPagePan: React.FC<{
  src: string; // путь в public/, напр. "collected/github/markitdown-narrow.png" или "collected/pages/..."
  at?: number;
  x?: number;
  y?: number;
  w?: number;
  h?: number; // доля H (напр. 0.44 или 0.62)
  panFrom?: number; // смещение Y в долях высоты картинки (0..0.8)
  panTo?: number;
  panAt?: number;
  panDur?: number;
  zoomFrom?: number;
  zoomTo?: number;
  label?: string;
  logoSrc?: string;
  badge?: string;
  darkBg?: boolean;
  rot?: number;
  children?: React.ReactNode; // напр. <TextHighlight />
}> = ({
  src,
  at = 0,
  x = 0.5,
  y = 0.46,
  w = 0.88,
  h = 0.48,
  panFrom = 0,
  panTo = 0,
  panAt = 12,
  panDur = 85,
  zoomFrom = 1.0,
  zoomTo = 1.04,
  label,
  logoSrc,
  badge,
  darkBg = false,
  rot = 0,
  children,
}) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, 12));
  const op = map(f, [at, at + 6], [0, 1], smooth);
  const sp = smooth(prog(f, panAt, panDur));
  const pan = lerp(panFrom, panTo, sp);
  const zoom = lerp(zoomFrom, zoomTo, sp);

  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        width: w * W,
        transform: `translate(-50%, -50%) translateY(${(1 - p) * H * 0.022}px) rotate(${rot}deg)`,
        opacity: op,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: H * 0.012,
      }}
    >
      {(label || logoSrc || badge) && (
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: W * 0.02,
            padding: `${H * 0.007}px ${W * 0.034}px`,
            borderRadius: 999,
            background: CH.card,
            border: `1.5px solid ${CH.line}`,
            boxShadow: `0 ${H * 0.006}px ${H * 0.018}px rgba(22,22,26,0.08)`,
          }}
        >
          {logoSrc && (
            <Img
              src={staticFile(logoSrc)}
              style={{ width: H * 0.024, height: H * 0.024, objectFit: "contain", borderRadius: 5, display: "block" }}
            />
          )}
          {label && (
            <span style={{ fontFamily: FONT.title.family, fontWeight: 800, fontSize: H * 0.02, color: CH.ink, letterSpacing: "-0.02em" }}>
              {label}
            </span>
          )}
          {badge && (
            <span
              style={{
                padding: `${H * 0.002}px ${W * 0.018}px`,
                borderRadius: 999,
                background: CH.coralSoft,
                color: CH.accent,
                fontFamily: FONT.mono.family,
                fontWeight: 700,
                fontSize: H * 0.0145,
              }}
            >
              {badge}
            </span>
          )}
        </div>
      )}

      <div
        style={{
          position: "relative",
          width: "100%",
          height: h * H,
          borderRadius: W * 0.034,
          overflow: "hidden",
          background: darkBg ? CH.dark : CH.card,
          border: `1.5px solid ${darkBg ? CH.darkBorder : CH.line}`,
          boxShadow: `0 ${H * 0.022}px ${H * 0.048}px rgba(22,22,26,0.16)`,
        }}
      >
        <div
          style={{
            position: "relative",
            width: "100%",
            transformOrigin: "50% 0%",
            transform: `translateY(${-pan * H * h}px) scale(${zoom})`,
          }}
        >
          <Img src={staticFile(src)} style={{ width: "100%", height: "auto", display: "block" }} />
          {children}
        </div>
      </div>
    </div>
  );
};
