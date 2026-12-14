// Фоны, фактуры, камера, объекты, декор и переходы (STYLE_BIBLE §2–5).
import React from "react";
import { AbsoluteFill, Img, useCurrentFrame, useVideoConfig, staticFile, random } from "remotion";
import { map, prog, lerp, MOTION, smooth, smoothOut, Easing } from "./anim";
// мягкие кривые вместо резких (правка заказчика): «in» — плавный разгон без рывка
const easeOut = smoothOut, easeInOut = smooth, easeIn = Easing.bezier(0.45, 0, 0.8, 0.35);
import { LOOKS } from "./tokens";

/* ---------- ФОНЫ ---------- */
export const FlatBg: React.FC<{ color: string }> = ({ color }) => <AbsoluteFill style={{ background: color }} />;

// B: светло-серый радиальный градиент, светлее в центре (R3 0–6: #EDEDED центр → #D9D9D9 края)
export const SoftGradientBg: React.FC<{ center?: string; edge?: string }> = ({ center = LOOKS.B.bg, edge = LOOKS.B.bgEdge }) => (
  <AbsoluteFill style={{ background: `radial-gradient(ellipse 75% 60% at 50% 45%, ${center} 35%, ${edge} 100%)` }} />
);

// C: «стол под окном» — светлый центр, тени переплёта окна, сильная виньетка (R4 3.5–9, R5 2–12)
export const GoboBg: React.FC<{ variant?: "window" | "blinds"; base?: string; drift?: boolean; strength?: number }> = ({ variant = "window", base = LOOKS.C.bgCenter, drift = true, strength = 1 }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const dx = drift ? f * 0.15 : 0;
  const bars =
    variant === "window"
      ? [
          { x: -0.1, y: 0.18, w: 1.4, h: 0.035, r: -32 },
          { x: -0.2, y: 0.52, w: 1.5, h: 0.035, r: -32 },
          { x: 0.18, y: -0.1, w: 0.03, h: 1.3, r: 28 },
          { x: 0.62, y: -0.1, w: 0.03, h: 1.3, r: 28 },
        ]
      : Array.from({ length: 6 }, (_, i) => ({ x: -0.3, y: -0.1 + i * 0.22, w: 1.8, h: 0.07, r: -38 }));
  return (
    <AbsoluteFill style={{ background: base, overflow: "hidden" }}>
      <AbsoluteFill style={{ filter: `blur(${W * 0.022}px)`, opacity: 0.55 * strength }}>
        {bars.map((b, i) => (
          <div key={i} style={{ position: "absolute", left: b.x * W + dx, top: b.y * H, width: b.w * W, height: b.h * H, background: "#5f5a55", transform: `rotate(${b.r}deg)`, transformOrigin: "0 0" }} />
        ))}
      </AbsoluteFill>
      <Vignette strength={0.75 * strength} />
    </AbsoluteFill>
  );
};

// D: ч/б «бумага» с пятном света (R7 0–11)
export const NoirBg: React.FC<{ dark?: boolean }> = ({ dark }) => (
  <AbsoluteFill style={{ background: dark ? `radial-gradient(ellipse 70% 55% at 50% 45%, #2a2a2a 0%, #050505 100%)` : `radial-gradient(ellipse 60% 50% at 55% 40%, #e2e2e2 0%, #b4b4b4 45%, #4a4a4a 100%)` }} />
);

export const Vignette: React.FC<{ strength?: number; color?: string }> = ({ strength = 0.6, color = "0,0,0" }) => (
  <AbsoluteFill style={{ background: `radial-gradient(ellipse 80% 70% at 50% 48%, rgba(${color},0) 45%, rgba(${color},${strength}) 100%)`, pointerEvents: "none" }} />
);

// плёночное зерно (D, R7; слабое в R4)
export const Grain: React.FC<{ opacity?: number }> = ({ opacity = 0.12 }) => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill style={{ opacity, mixBlendMode: "overlay", pointerEvents: "none" }}>
      <svg width="100%" height="100%">
        <filter id={`g${f % 8}`}>
          <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" seed={f % 8} />
          <feColorMatrix type="saturate" values="0" />
        </filter>
        <rect width="100%" height="100%" filter={`url(#g${f % 8})`} />
      </svg>
    </AbsoluteFill>
  );
};

// хроматическая аберрация по краям форм (R7 11.7: красный/голубой сдвиг ≈3–4px @720 → 0.5% W)
export const Chroma: React.FC<{ children: React.ReactNode; amount?: number }> = ({ children, amount = 0.005 }) => {
  const { width: W } = useVideoConfig();
  const d = W * amount;
  return <AbsoluteFill style={{ filter: `drop-shadow(${d}px 0 0 rgba(255,30,40,0.55)) drop-shadow(${-d}px 0 0 rgba(0,220,230,0.5))` }}>{children}</AbsoluteFill>;
};

/* ---------- КАМЕРА ---------- */
// keys: [{f, s, x, y, r, b}] — кадр, масштаб, сдвиг (доли кадра), поворот (°), blur (доли W)
export type CamKey = { f: number; s?: number; x?: number; y?: number; r?: number; b?: number; e?: "in" | "out" | "inout" | "lin" };
export const Camera: React.FC<{ keys: CamKey[]; children: React.ReactNode; origin?: string }> = ({ keys, children, origin = "50% 45%" }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const get = (prop: "s" | "x" | "y" | "r" | "b", def: number) => {
    let ks = keys.filter((k) => k[prop] !== undefined);
    if (!ks.length) return def;
    // свойство, впервые заданное в позднем ключе, держит значение по умолчанию до предыдущего ключа (иначе blur «протекал» на всю сцену)
    if (ks[0].f > 0) {
      const prev = Math.max(0, ...keys.filter((k) => k.f < ks[0].f).map((k) => k.f));
      ks = [{ f: prev, [prop]: def } as CamKey, ...ks];
    }
    if (f <= ks[0].f) return ks[0][prop]!;
    for (let i = 1; i < ks.length; i++) {
      if (f <= ks[i].f) {
        const e = ks[i].e === "in" ? easeIn : ks[i].e === "out" ? easeOut : ks[i].e === "lin" ? (t: number) => t : easeInOut;
        return lerp(ks[i - 1][prop]!, ks[i][prop]!, e(prog(f, ks[i - 1].f, ks[i].f - ks[i - 1].f)));
      }
    }
    return ks[ks.length - 1][prop]!;
  };
  const s = get("s", 1), x = get("x", 0), y = get("y", 0), r = get("r", 0), b = get("b", 0);
  return (
    <AbsoluteFill style={{ transform: `translate(${x * W}px, ${y * H}px) scale(${s}) rotate(${r}deg)`, transformOrigin: origin, filter: b > 0.0005 ? `blur(${b * W}px)` : undefined }}>
      {children}
    </AbsoluteFill>
  );
};

/* ---------- ОБЪЕКТЫ (cut-out) ---------- */
export type Enter = "none" | "fade" | "blur" | "fly" | "grow" | "flip";
export const Cutout: React.FC<{
  src: string; x: number; y: number; w: number; at?: number; enter?: Enter; dur?: number; from?: [number, number]; rot?: number;
  driftRot?: number; driftY?: number; shadow?: number; gray?: boolean; flipAt?: number; flipSrc?: string; style?: React.CSSProperties;
}> = ({ src, x, y, w, at = 0, enter = "fade", dur = 8, from = [0.6, -0.3], rot = 0, driftRot = 0.6, driftY = 0.004, shadow = 1, gray, flipAt, flipSrc, style }) => {
  const f = useCurrentFrame();
  const { width: W, height: H, fps } = useVideoConfig();
  const k = fps / 30;
  const D = dur * k * MOTION.slow;
  const p = easeOut(prog(f, at, D));
  let tx = 0, ty = 0, sc = 1, rr = rot, op = 1, bl = 0, ry = 0;
  if (f < at) op = 0;
  if (enter === "fade") op *= smooth(prog(f, at, D));
  if (enter === "blur") { op *= smooth(prog(f, at, D * 0.7)); bl = (1 - p) * 0.02 * W; }
  if (enter === "fly") { tx = (1 - p) * from[0] * W; ty = (1 - p) * from[1] * H; rr = rot + (1 - p) * 70; bl = (1 - p) * 0.015 * W; } // O1 R4 3.5, R5 0.05
  if (enter === "grow") { sc = p; } // O2 R3 1.4
  // O3 переворот (R4 11.5–11.8): rotateY 0→90 (меняем картинку) 90→0
  let img = src;
  if (flipAt !== undefined) {
    const q = prog(f, flipAt, 10 * k);
    ry = q < 0.5 ? q * 180 : (q - 1) * 180;
    if (q >= 0.5 && flipSrc) img = flipSrc;
    bl += Math.sin(q * Math.PI) * 0.006 * W;
  }
  // O4 медленный дрейф
  const t = (f - at) / fps;
  rr += Math.sin(t * 0.9) * driftRot;
  ty += Math.sin(t * 0.7) * driftY * H;
  const sh = shadow > 0 ? `drop-shadow(${0.012 * W * shadow}px ${0.02 * W * shadow}px ${0.03 * W * shadow}px rgba(0,0,0,${0.38 * Math.min(1, shadow)}))` : "";
  return (
    <div style={{ position: "absolute", left: x * W - (w * W) / 2, top: y * H, width: w * W, transform: `translate(${tx}px, ${ty}px) perspective(${W * 2}px) rotateY(${ry}deg) rotate(${rr}deg) scale(${sc})`, opacity: op, filter: `${sh} ${gray ? "grayscale(1) contrast(1.05)" : ""} ${bl > 0.1 ? `blur(${bl}px)` : ""}`, ...style }}>
      <Img src={img.startsWith("http") ? img : staticFile(img)} style={{ width: "100%", display: "block" }} />
    </div>
  );
};

/* ---------- УХОД НА ЗАДНИЙ ПЛАН (правка заказчика: не убирать, а отодвигать) ---------- */
// Recede: элемент не исчезает, когда появляется следующий, а уходит назад — уменьшается, размывается, тускнеет —
// или отъезжает в сторону, освобождая место новому. Так зритель видит связь: список копится, предмет → его награда и т.п.
// mode: "back" — назад по центру; "left" / "right" — назад со сдвигом в сторону; "up" — вверх (для стека текста).
// Остаётся на экране до конца сцены. Возврат в фокус — focusAt (например, «рифма» в финале).
export const Recede: React.FC<{
  at: number; mode?: "back" | "left" | "right" | "up"; dur?: number; depth?: number; dim?: number; focusAt?: number;
  origin?: string; children: React.ReactNode;
}> = ({ at, mode = "back", dur = 14, depth = 1, dim = 0.45, focusAt, origin = "50% 50%", children }) => {
  const f = useCurrentFrame();
  const { width: W, height: H, fps } = useVideoConfig();
  const D = dur * (fps / 30) * MOTION.slow;
  let p = smooth(prog(f, at, D));
  if (focusAt !== undefined) p *= 1 - smooth(prog(f, focusAt, D));
  const side = mode === "left" ? -1 : mode === "right" ? 1 : 0;
  const tx = side * 0.24 * W * p * depth;
  const ty = (mode === "up" ? -0.12 * H : 0) * p * depth;
  const sc = lerp(1, mode === "up" ? 0.82 : 0.72, p * depth);
  const bl = 0.009 * W * p * depth;
  const op = lerp(1, dim, p);
  return (
    <AbsoluteFill style={{ transform: `translate(${tx}px, ${ty}px) scale(${sc})`, transformOrigin: origin, opacity: op, filter: bl > 0.2 ? `blur(${bl}px) saturate(${lerp(1, 0.75, p)})` : undefined }}>
      {children}
    </AbsoluteFill>
  );
};

/* ---------- ДЕКОР ---------- */
// R1: чёрные размытые 4-лучевые «лезвия» в углах; на склейке влетают крупно и поворачиваются (R1 36.70–37.2, 43.7)
export const Blades: React.FC<{ at?: number; corner?: "tl" | "br" | "both"; enter?: boolean }> = ({ at = 0, corner = "both", enter = true }) => {
  const f = useCurrentFrame();
  const { width: W, fps } = useVideoConfig();
  const k = fps / 30;
  const p = enter ? easeOut(prog(f, at, 12 * k * MOTION.slow)) : 1;
  const fadeIn = enter ? smooth(prog(f, at, 8 * k * MOTION.slow)) : 1;
  const t = (f - at) / fps;
  const star = (key: string, x: number, y: number, base: number, dir: number) => (
    // откалибровано по R1 20.6/36.7: луч ≈ 0.55W, тонкий, размытый к основанию
    <svg key={key} viewBox="-100 -100 200 200" style={{ position: "absolute", left: x - W * 0.6, top: y - W * 0.6, width: W * 1.2, height: W * 1.2, transform: `rotate(${base + dir * (t * 3 + (1 - p) * 45)}deg) scale(${lerp(1.35, 1, p)})`, filter: `blur(${W * 0.013}px)`, opacity: fadeIn }}>
      <path d="M0,-98 C4,-15 15,-4 98,0 C15,4 4,15 0,98 C-4,15 -15,4 -98,0 C-15,-4 -4,-15 0,-98 Z" fill="#000" />
      <circle r="14" fill="#000" style={{ filter: "blur(6px)" }} />
    </svg>
  );
  const { height: H } = useVideoConfig();
  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {corner !== "br" && star("a", -W * 0.13, -H * 0.06, 35, 1)}
      {corner !== "tl" && star("b", W * 1.13, H * 1.05, 25, -1)}
    </AbsoluteFill>
  );
};

// O6: серая S-дуга, рисуется (R1 0.4–0.93, R2 3.0–3.8)
export const SLine: React.FC<{ at?: number; dur?: number; color?: string; width?: number; d?: string }> = ({ at = 0, dur = 16, color = "#D1D1D0", width = 0.045, d = "M -0.05 0.75 C 0.25 0.70, 0.35 0.35, 0.55 0.25 S 0.85 0.05, 1.05 0.02" }) => {
  const f = useCurrentFrame();
  const { width: W, height: H, fps } = useVideoConfig();
  const p = easeInOut(prog(f, at, dur * (fps / 30) * MOTION.slow));
  return (
    <svg viewBox="0 0 1 1" preserveAspectRatio="none" style={{ position: "absolute", inset: 0, width: W, height: H }}>
      <path d={d} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - p} vectorEffect="none" style={{ transform: `scaleY(1)` }} />
    </svg>
  );
};

// R1 44: точечная сетка в круглой маске
export const DotGrid: React.FC<{ x?: number; y?: number; r?: number; at?: number; color?: string }> = ({ x = 0.5, y = 0.45, r = 0.26, at = 0, color = "#9A9A9A" }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const op = smooth(prog(f, at, 10 * MOTION.slow));
  const R = r * W;
  return (
    <div style={{ position: "absolute", left: x * W - R, top: y * H - R, width: 2 * R, height: 2 * R, opacity: op, backgroundImage: `radial-gradient(circle, ${color} ${W * 0.005}px, transparent ${W * 0.0062}px)`, backgroundSize: `${W * 0.04}px ${W * 0.04}px`, WebkitMaskImage: "radial-gradient(circle, #000 45%, transparent 70%)" }} />
  );
};

// R7 13–19: миллиметровка
export const GraphPaper: React.FC<{ x?: number; y?: number; w?: number; h?: number; color?: string }> = ({ x = 0.1, y = 0.3, w = 0.8, h = 0.35, color = "rgba(30,30,30,0.35)" }) => {
  const { width: W, height: H } = useVideoConfig();
  return <div style={{ position: "absolute", left: x * W, top: y * H, width: w * W, height: h * H, backgroundImage: `linear-gradient(${color} 1px, transparent 1px), linear-gradient(90deg, ${color} 1px, transparent 1px)`, backgroundSize: `${W * 0.055}px ${W * 0.055}px`, WebkitMaskImage: "radial-gradient(ellipse 60% 60%, #000 55%, transparent 80%)" }} />;
};

/* ---------- ПЕРЕХОДЫ ---------- */
// X4: вспышка 1–2 кадра (white | negative) (R4 0.0–0.11, 1.17; R3 16.6)
export const Flash: React.FC<{ at: number; kind?: "white" | "negative"; frames?: number; children?: React.ReactNode }> = ({ at, kind = "white", frames = 2 }) => {
  const f = useCurrentFrame();
  // правка заказчика: вместо 1–2 кадров — мягкий засвет (подъём и спад)
  const D = Math.max(frames, 4) * MOTION.slow * 1.5;
  if (f < at - D / 2 || f >= at + D) return null;
  const o = f < at ? smooth(prog(f, at - D / 2, D / 2)) : 1 - smooth(prog(f, at, D));
  if (kind === "white") return <AbsoluteFill style={{ background: "#fff", opacity: 0.85 * o }} />;
  return o < 0.5 ? null : <AbsoluteFill style={{ backdropFilter: "invert(1) hue-rotate(180deg)", WebkitBackdropFilter: "invert(1)" }} />;
};

// X5: whip — горизонтальный смаз (имитация motion blur повтором слоя)
export const Whip: React.FC<{ at: number; dur?: number; dir?: 1 | -1; children: React.ReactNode }> = ({ at, dur = 5, dir = 1, children }) => {
  const f = useCurrentFrame();
  const { width: W } = useVideoConfig();
  const p = prog(f, at, dur);
  const amp = Math.sin(p * Math.PI);
  if (amp <= 0) return <AbsoluteFill>{children}</AbsoluteFill>;
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      {[0, 1, 2, 3, 4].map((i) => (
        <AbsoluteFill key={i} style={{ transform: `translateX(${dir * amp * W * 0.12 + i * amp * W * 0.04}px) scale(${1 + amp * 0.25})`, opacity: i === 0 ? 1 : 0.35 }}>
          {children}
        </AbsoluteFill>
      ))}
    </AbsoluteFill>
  );
};

/* ---------- ПЛАВНАЯ СМЕНА СЦЕН (правка заказчика) ---------- */
// Shot: сцена с мягким входом и выходом вместо жёсткой склейки. Соседние Shot перекрываются на `overlap` кадров:
// уходящая сцена растворяется с размытием и лёгким наездом, входящая проявляется из размытия и чуть «оседает».
// Логика взята из референсных переходов (наезд-выход R1 43.0, rack-focus входа R4 3.5), но растянута во времени.
export const Shot: React.FC<{ dur?: number; inF?: number; outF?: number; first?: boolean; last?: boolean; children: React.ReactNode }> = ({ dur, inF = 12, outF = 12, first, last, children }) => {
  const f = useCurrentFrame();
  const { width: W, durationInFrames } = useVideoConfig();
  const D = dur ?? durationInFrames;
  const pin = first ? 1 : smooth(prog(f, 0, inF));
  const pout = last ? 0 : smooth(prog(f, D - outF, outF));
  const op = pin * (1 - pout);
  const blur = (1 - pin) * 0.012 * W + pout * 0.014 * W;
  const sc = lerp(1.04, 1, pin) * lerp(1, 1.06, pout);
  return (
    <AbsoluteFill style={{ opacity: op, transform: `scale(${sc})`, filter: blur > 0.2 ? `blur(${blur}px)` : undefined }}>
      {children}
    </AbsoluteFill>
  );
};
