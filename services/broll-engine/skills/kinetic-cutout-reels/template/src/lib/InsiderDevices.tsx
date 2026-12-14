// 22 проверенных визуальных приёма v3.0 из глубокого разбора 28 из топ-30 Shorts @InsiderForce (12 видео целиком в движении),
// адаптированные под единую кремово-терракотовую палитру и быстрый темп нашего канала.
import React from "react";
import { Img, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { easeOut, lerp, map, prog, smooth, smoothOut } from "./anim";
import { BrandIcon, BrandName } from "./BrandIcons";
import { CH, FONT, springPop, UiIcon, UiIconName } from "./ChannelTheme";

// ── 1. BrowserShot + LiveWebShot + HighlightBox ─────────────────────────────
// Реальный 2× Retina скриншот сайта/GitHub: поддерживает безрамочный чистый вид (frameless),
// живую вертикальную прокрутку длинной страницы (scrollFrom→scrollTo) и двухфазный 2.5× наезд/панораму (#04, #07, #08, #10, #15)
export const BrowserShot: React.FC<{
  src: string;
  url?: string;
  at?: number;
  x: number;
  y: number;
  w: number;
  h?: number; // высота окна в долях H (нужна при прокрутке длинного --full скриншота)
  light?: boolean;
  frameless?: boolean; // v3.0: без верхней полоски и тяжёлой обводки — чистая карточка с многослойной мягкой тенью
  zoomFrom?: number;
  zoomTo?: number;
  zoomAt?: number;
  zoomDur?: number;
  zoomOrigin?: string;
  scrollFrom?: number; // прокрутка длинной картинки в px от верха (0 → -450)
  scrollTo?: number;
  scrollAt?: number;
  scrollDur?: number;
  panFrom?: [number, number]; // горизонтально-вертикальный проезд внутри увеличенного экрана (% от ширины/высоты)
  panTo?: [number, number];
  rot?: number;
  accentGlow?: string;
  children?: React.ReactNode;
}> = ({
  src,
  url = "",
  at = 0,
  x,
  y,
  w,
  h,
  light = false,
  frameless = false,
  zoomFrom = 1.0,
  zoomTo = 1.05,
  zoomAt,
  zoomDur = 90,
  zoomOrigin = "50% 45%",
  scrollFrom = 0,
  scrollTo = 0,
  scrollAt,
  scrollDur = 110,
  panFrom,
  panTo,
  rot = 0,
  accentGlow,
  children,
}) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, 11));
  const op = map(f, [at, at + 7], [0, 1], smooth);
  const zp = smoothOut(prog(f, zoomAt ?? at, zoomDur));
  const imgZoom = lerp(zoomFrom, zoomTo, zp);
  const sp = smooth(prog(f, scrollAt ?? at + 8, scrollDur));
  const scrollY = lerp(scrollFrom, scrollTo, sp);
  const panX = panFrom && panTo ? lerp(panFrom[0], panTo[0], zp) : 0;
  const panY = panFrom && panTo ? lerp(panFrom[1], panTo[1], zp) : 0;

  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        width: w * W,
        transform: `translate(-50%, -50%) translateY(${(1 - p) * H * 0.028}px) scale(${lerp(0.94, 1, p)}) rotate(${rot}deg)`,
        opacity: op,
        background: light ? "#FFFFFF" : "#12141A",
        border: frameless ? "none" : `2px solid ${accentGlow ?? (light ? CH.line : "#2D313D")}`,
        borderRadius: W * (frameless ? 0.036 : 0.032),
        overflow: "hidden",
        boxShadow: frameless
          ? `0 ${H * 0.024}px ${H * 0.052}px rgba(18,20,26,0.18), 0 ${H * 0.006}px ${H * 0.014}px rgba(18,20,26,0.08)`
          : `0 ${H * 0.018}px ${H * 0.038}px rgba(14,16,24,${light ? 0.16 : 0.34}), 0 3px 10px rgba(14,16,24,0.14)`,
      }}
    >
      {!frameless && (
        <div
          style={{
            height: H * 0.028,
            background: light ? "#F5F3EF" : "#181B22",
            borderBottom: `1px solid ${light ? CH.line : "#2A2E39"}`,
            padding: `0 ${W * 0.024}px`,
            display: "flex",
            alignItems: "center",
            gap: W * 0.014,
          }}
        >
          <div style={{ display: "flex", gap: 6 }}>
            <div style={{ width: 9, height: 9, borderRadius: "50%", background: "#FF5F56" }} />
            <div style={{ width: 9, height: 9, borderRadius: "50%", background: "#FFBD2E" }} />
            <div style={{ width: 9, height: 9, borderRadius: "50%", background: "#27C93F" }} />
          </div>
          <div
            style={{
              flex: 1,
              background: light ? "#FFFFFF" : "#101218",
              border: `1px solid ${light ? CH.line : "#262A35"}`,
              borderRadius: 6,
              padding: "2px 10px",
              fontFamily: FONT.mono.family,
              fontSize: H * 0.0125,
              color: light ? CH.muted : "#A8AEBF",
              textAlign: "center",
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
          >
            {url}
          </div>
        </div>
      )}
      <div style={{ position: "relative", overflow: "hidden", width: "100%", height: h ? h * H : undefined }}>
        <Img
          src={staticFile(src)}
          style={{
            width: "100%",
            height: "auto",
            display: "block",
            transform: `translate(${panX}%, ${panY}%) translateY(${scrollY}px) scale(${imgZoom})`,
            transformOrigin: zoomOrigin,
          }}
        />
        {children}
      </div>
    </div>
  );
};

// Короткая обёртка v3.0 для живой безрамочной карточки сайта/скролла/статистики GitHub
export const LiveWebShot: React.FC<Omit<React.ComponentProps<typeof BrowserShot>, "frameless">> = (props) => (
  <BrowserShot {...props} frameless />
);

// Подсветка нужной кнопки/строки прямо поверх BrowserShot (процентные координаты от картинки)
export const HighlightBox: React.FC<{
  at: number; left?: string; right?: string; top: string; width: string; height: string; color?: string;
}> = ({ at, left, right, top, width, height, color = "#F5B935" }) => {
  const f = useCurrentFrame();
  const op = map(f, [at, at + 9], [0, 1], smooth);
  const pulse = 1 + Math.sin(f * 0.16) * 0.03;
  return (
    <div
      style={{
        position: "absolute",
        left,
        right,
        top,
        width,
        height,
        borderRadius: 8,
        border: `2.5px solid ${color}`,
        boxShadow: `0 0 18px ${color}B8`,
        opacity: op,
        transform: `scale(${pulse})`,
        pointerEvents: "none",
      }}
    />
  );
};

// ── 2. PhoneFrame ───────────────────────────────────────────────────────────
// Чистый корпус iPhone для мобильного скриншота (capture.mjs --mobile) или 2×2 сетки логотипов (#01, #03, #09)
export const PhoneFrame: React.FC<{
  at?: number;
  x: number;
  y: number;
  w: number;
  src?: string;
  rot?: number;
  children?: React.ReactNode;
}> = ({ at = 0, x, y, w, src, rot = 0, children }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, 12));
  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        width: w * W,
        transform: `translate(-50%, -50%) translateY(${(1 - p) * H * 0.04}px) scale(${lerp(0.92, 1, p)}) rotate(${rot}deg)`,
        opacity: map(f, [at, at + 7], [0, 1], smooth),
        background: CH.card,
        border: `${Math.max(4, W * 0.007)}px solid ${CH.dark}`,
        borderRadius: W * 0.062,
        padding: src ? 0 : `${H * 0.02}px ${W * 0.038}px ${H * 0.024}px`,
        boxSizing: "border-box",
        overflow: "hidden",
        boxShadow: `0 ${H * 0.022}px ${H * 0.042}px rgba(22,24,29,0.22)`,
      }}
    >
      <div
        style={{
          position: src ? "absolute" : "relative",
          left: src ? "50%" : undefined,
          top: src ? H * 0.012 : undefined,
          transform: src ? "translateX(-50%)" : undefined,
          zIndex: 2,
          width: W * 0.16,
          height: H * 0.0085,
          borderRadius: 999,
          background: CH.dark,
          margin: src ? undefined : `0 auto ${H * 0.014}px`,
        }}
      />
      {src ? <Img src={staticFile(src)} style={{ width: "100%", height: "auto", display: "block" }} /> : children}
    </div>
  );
};

// ── 3. RailMedallion ────────────────────────────────────────────────────────
// Фирменная скользящая рельса с круглой 3D-шайбой логотипа сверху/снизу кадра (#03, #08, #09)
export const RailMedallion: React.FC<{
  side: "left" | "right";
  y: number;
  at?: number;
  slideFrom?: number;
  slideTo?: number;
  icon?: BrandName;
  stickerSrc?: string;
  label?: string;
  darkDisc?: boolean;
  iconColor?: string;
}> = ({ side, y, at = 0, slideFrom = 0.25, slideTo = 0.56, icon, stickerSrc, label, darkDisc = false, iconColor = CH.coral }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, 16));
  const len = lerp(slideFrom, slideTo, p) * W;
  const h = H * 0.056;
  const disc = h * 1.18;

  return (
    <div
      style={{
        position: "absolute",
        top: y * H,
        left: side === "left" ? -h * 0.3 : undefined,
        right: side === "right" ? -h * 0.3 : undefined,
        width: len,
        height: h,
        borderRadius: h / 2,
        background: `linear-gradient(180deg, #FFFFFF 0%, ${CH.soft} 100%)`,
        border: `1.5px solid ${CH.line}`,
        boxShadow: `0 ${H * 0.008}px ${H * 0.02}px rgba(22,22,26,0.12)`,
        display: "flex",
        alignItems: "center",
        justifyContent: side === "left" ? "flex-end" : "flex-start",
        padding: side === "left" ? `0 ${disc * 0.12}px 0 ${h * 0.5}px` : `0 ${h * 0.5}px 0 ${disc * 0.12}px`,
        opacity: map(f, [at, at + 7], [0, 1], smooth),
      }}
    >
      {label && (
        <span
          style={{
            fontFamily: FONT.mono.family,
            fontWeight: 800,
            fontSize: H * 0.021,
            color: CH.ink,
            margin: "0 auto",
            letterSpacing: "0.02em",
          }}
        >
          {label}
        </span>
      )}
      {(icon || stickerSrc) && (
        <div
          style={{
            width: disc,
            height: disc,
            borderRadius: "50%",
            background: darkDisc ? CH.dark : "#FFFFFF",
            border: `2px solid ${darkDisc ? CH.darkBorder : CH.line}`,
            boxShadow: `0 6px 16px rgba(22,22,26,${darkDisc ? 0.32 : 0.16})`,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            flexShrink: 0,
            overflow: "hidden",
          }}
        >
          {stickerSrc ? (
            <Img src={staticFile(stickerSrc)} style={{ width: "74%", height: "auto" }} />
          ) : (
            <BrandIcon name={icon!} size={disc * 0.54} color={iconColor} />
          )}
        </div>
      )}
    </div>
  );
};

// ── 4. CircuitTree ──────────────────────────────────────────────────────────
// 90°-линии микросхемы с бегущими импульсами, связывающие объекты в кадре (#02, #04, #10)
export const CircuitTree: React.FC<{
  at?: number;
  dur?: number;
  paths: string[]; // SVG-пути в нормализованных координатах 0..1080 × 0..1920
  nodes?: [number, number][];
  color?: string;
  pulse?: boolean;
}> = ({ at = 0, dur = 16, paths, nodes = [], color = CH.coral, pulse = true }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = easeOut(prog(f, at, dur));
  const dashOffset = -(f * 3.5) % 48;

  return (
    <svg viewBox="0 0 1080 1920" style={{ position: "absolute", inset: 0, width: W, height: H, pointerEvents: "none" }}>
      {paths.map((d, i) => (
        <g key={i}>
          <path d={d} fill="none" stroke={CH.faint} strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - p} opacity={0.85} />
          {pulse && p > 0.7 && (
            <path d={d} fill="none" stroke={color} strokeWidth="4.5" strokeLinecap="round" strokeDasharray="16 32" strokeDashoffset={dashOffset} opacity={0.9} />
          )}
        </g>
      ))}
      {nodes.map(([nx, ny], i) => (
        <circle key={i} cx={nx} cy={ny} r={8} fill="#FFFFFF" stroke={color} strokeWidth="4" opacity={p} />
      ))}
    </svg>
  );
};

// ── 5. OrbitRing ────────────────────────────────────────────────────────────
// Вращающееся орбитальное кольцо круглых логотипов вокруг центрального узла (#02)
export const OrbitRing: React.FC<{
  at?: number;
  x: number;
  y: number;
  radius: number; // в долях W
  brands: { name: BrandName; color?: string; bg?: string }[];
  center?: React.ReactNode;
  speed?: number;
}> = ({ at = 0, x, y, radius, brands, center, speed = 0.016 }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, 14));
  const R = radius * W;
  const cx = x * W;
  const cy = y * H;
  const tile = W * 0.115;

  return (
    <div style={{ position: "absolute", inset: 0, pointerEvents: "none", opacity: map(f, [at, at + 8], [0, 1], smooth) }}>
      {/* Пунктирная орбита */}
      <div
        style={{
          position: "absolute",
          left: cx - R,
          top: cy - R,
          width: R * 2,
          height: R * 2,
          borderRadius: "50%",
          border: `2px dashed ${CH.faint}`,
          transform: `scale(${lerp(0.7, 1, p)})`,
        }}
      />
      {/* Центральный узел */}
      {center && (
        <div style={{ position: "absolute", left: cx, top: cy, transform: `translate(-50%, -50%) scale(${Math.max(0.001, springPop(f, at, 11, 1.35))})` }}>
          {center}
        </div>
      )}
      {/* Вращающиеся значки по орбите */}
      {brands.map((b, i) => {
        const ang = (i / brands.length) * Math.PI * 2 + f * speed - Math.PI / 2;
        const bx = cx + Math.cos(ang) * R * p;
        const by = cy + Math.sin(ang) * R * p;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: bx,
              top: by,
              width: tile,
              height: tile,
              transform: `translate(-50%, -50%) scale(${Math.max(0.001, springPop(f, at + 3 + i * 2, 10, 1.3))})`,
              borderRadius: "50%",
              background: b.bg ?? "#FFFFFF",
              border: `2px solid ${CH.line}`,
              boxShadow: `0 8px 18px rgba(22,22,26,0.14)`,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <BrandIcon name={b.name} size={tile * 0.54} color={b.color ?? CH.ink} />
          </div>
        );
      })}
    </div>
  );
};

// ── 6. IconList ─────────────────────────────────────────────────────────────
// Чёткий список со смысловыми микро-иконками / ✦ / ⊗ / → (#03, #05, #06, #08, #10)
export const IconList: React.FC<{
  x: number;
  y: number;
  w?: number;
  items: { text: string; sub?: string; at: number; icon?: UiIconName; brand?: BrandName; color?: string; badge?: "sparkle" | "xcircle" | "arrow" }[];
  align?: "left" | "center";
}> = ({ x, y, w = 0.8, items, align = "left" }) => {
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
        gap: H * 0.015,
      }}
    >
      {items.map((it, i) => {
        const p = smoothOut(prog(f, it.at, 9));
        const col = it.color ?? CH.coral;
        return (
          <div
            key={i}
            style={{
              display: "flex",
              alignItems: "center",
              gap: W * 0.026,
              opacity: p,
              transform: `translateY(${(1 - p) * 16}px)`,
            }}
          >
            {it.brand ? (
              <BrandIcon name={it.brand} size={W * 0.056} color={col} />
            ) : it.icon ? (
              <UiIcon name={it.icon} size={W * 0.052} color={col} strokeWidth={2.3} />
            ) : it.badge === "xcircle" ? (
              <div style={{ width: W * 0.052, height: W * 0.052, borderRadius: "50%", background: CH.dark, display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
                <UiIcon name="x" size={W * 0.03} color="#FFFFFF" strokeWidth={3} />
              </div>
            ) : it.badge === "arrow" ? (
              <span style={{ fontFamily: FONT.title.family, fontWeight: 900, fontSize: H * 0.028, color: col }}>→</span>
            ) : (
              <UiIcon name="sparkle" size={W * 0.044} color={col} />
            )}
            <div>
              <div style={{ fontFamily: FONT.title.family, fontWeight: 700, fontSize: H * 0.026, color: CH.ink, lineHeight: 1.15 }}>
                {it.text}
              </div>
              {it.sub && (
                <div style={{ fontFamily: FONT.sub.family, fontWeight: 500, fontSize: H * 0.017, color: CH.muted, marginTop: 2 }}>
                  {it.sub}
                </div>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
};

// ── 7. BlackMarker ──────────────────────────────────────────────────────────
// Резкая чёрная/терракотовая плашка-маркер с белым текстом на ударной фразе (#04, #05, #10)
export const BlackMarker: React.FC<{
  at: number; bg?: string; fg?: string; dur?: number; children: React.ReactNode;
}> = ({ at, bg = CH.dark, fg = "#FFFFFF", dur = 8, children }) => {
  const f = useCurrentFrame();
  const p = easeOut(prog(f, at, dur));
  return (
    <span style={{ position: "relative", display: "inline-block", padding: "0.08em 0.28em", borderRadius: "0.14em" }}>
      <span
        style={{
          position: "absolute",
          inset: 0,
          background: bg,
          borderRadius: "0.14em",
          transform: `scaleX(${p})`,
          transformOrigin: "0 50%",
        }}
      />
      <span style={{ position: "relative", color: fg, opacity: map(f, [at + 1, at + 5], [0, 1], smooth) }}>{children}</span>
    </span>
  );
};

// ── 8. CompareRow ───────────────────────────────────────────────────────────
// Чистое сравнение цифр/цен на сетке («$20 > $200», «49× меньше токенов») (#04, #07)
export const CompareRow: React.FC<{
  at: number;
  x?: number;
  y: number;
  left: string;
  op?: string;
  right: string;
  sub?: string;
  accent?: string;
}> = ({ at, x = 0.5, y, left, op = ">", right, sub, accent = CH.accent }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, 11));
  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        transform: `translate(-50%, -50%) scale(${lerp(0.92, 1, p)})`,
        opacity: p,
        display: "flex",
        flexDirection: "column",
        alignItems: "center",
        gap: H * 0.008,
      }}
    >
      <div style={{ display: "flex", alignItems: "baseline", gap: W * 0.028, whiteSpace: "nowrap" }}>
        <span style={{ fontFamily: FONT.hero.family, fontWeight: 900, fontSize: H * 0.062, color: CH.ink, letterSpacing: "-0.04em", whiteSpace: "nowrap" }}>{left}</span>
        <span style={{ fontFamily: FONT.hero.family, fontWeight: 900, fontSize: H * 0.046, color: accent, whiteSpace: "nowrap" }}>{op}</span>
        <span style={{ fontFamily: FONT.hero.family, fontWeight: 800, fontSize: H * 0.048, color: CH.faint, textDecoration: "line-through", letterSpacing: "-0.03em", whiteSpace: "nowrap" }}>{right}</span>
      </div>
      {sub && (
        <span style={{ fontFamily: FONT.lead.family, fontWeight: 700, fontSize: H * 0.02, color: CH.muted, whiteSpace: "nowrap", textAlign: "center" }}>{sub}</span>
      )}
    </div>
  );
};

// ── 9. UrlPill & PromptCard ─────────────────────────────────────────────────
// Парящая адресная строка «🔒 site.com» и белая карточка промпта с кнопкой копирования (#10)
export const UrlPill: React.FC<{ at?: number; x?: number; y: number; url: string }> = ({ at = 0, x = 0.5, y, url }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const sc = springPop(f, at, 10, 1.35);
  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        transform: `translate(-50%, -50%) scale(${Math.max(0.001, sc)})`,
        opacity: map(f, [at, at + 6], [0, 1], smooth),
        background: "#FFFFFF",
        border: `1.5px solid ${CH.line}`,
        borderRadius: 999,
        padding: `${H * 0.01}px ${W * 0.045}px`,
        display: "flex",
        alignItems: "center",
        gap: W * 0.02,
        boxShadow: `0 ${H * 0.01}px ${H * 0.024}px rgba(22,22,26,0.12)`,
      }}
    >
      <UiIcon name="lock" size={W * 0.038} color={CH.green} strokeWidth={2.5} />
      <span style={{ fontFamily: FONT.mono.family, fontWeight: 700, fontSize: H * 0.0185, color: CH.ink, whiteSpace: "nowrap" }}>{url}</span>
    </div>
  );
};

export const PromptCard: React.FC<{
  at?: number; x?: number; y: number; w?: number; text: string; buttonLabel?: string; copyAt?: number;
}> = ({ at = 0, x = 0.5, y, w = 0.82, text, buttonLabel = "Скопировать", copyAt }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, 10));
  const copied = copyAt !== undefined && f >= copyAt;
  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        width: w * W,
        transform: `translate(-50%, -50%) translateY(${(1 - p) * 20}px) scale(${lerp(0.95, 1, p)})`,
        opacity: p,
        background: "#FFFFFF",
        border: `1.5px solid ${CH.line}`,
        borderRadius: W * 0.032,
        padding: `${H * 0.018}px ${W * 0.04}px`,
        boxShadow: `0 ${H * 0.014}px ${H * 0.028}px rgba(22,22,26,0.12)`,
        display: "flex",
        flexDirection: "column",
        gap: H * 0.014,
      }}
    >
      <div style={{ fontFamily: FONT.mono.family, fontWeight: 600, fontSize: H * 0.017, color: CH.ink2, lineHeight: 1.4 }}>
        {text}
      </div>
      <div
        style={{
          alignSelf: "center",
          background: copied ? CH.green : CH.accent,
          color: "#FFFFFF",
          borderRadius: 12,
          padding: `${H * 0.009}px ${W * 0.048}px`,
          fontFamily: FONT.lead.family,
          fontWeight: 800,
          fontSize: H * 0.017,
          display: "flex",
          alignItems: "center",
          gap: 8,
        }}
      >
        <UiIcon name={copied ? "check" : "copy"} size={W * 0.036} color="#FFFFFF" strokeWidth={2.5} />
        {copied ? "Скопировано" : buttonLabel}
      </div>
    </div>
  );
};

// ── 10. ShatterOverlay ──────────────────────────────────────────────────────
// Анимированные трещины-паутина + режим реальных разлетающихся осколков shards (#02, #04, #17)
export const ShatterOverlay: React.FC<{ at: number; color?: string; shards?: boolean }> = ({ at, color = CH.ink, shards = false }) => {
  const f = useCurrentFrame();
  const p = easeOut(prog(f, at, 10));
  if (p <= 0.01) return null;
  const cracks = [
    "M50 50 L22 14 L5 4",
    "M50 50 L78 16 L96 8",
    "M50 50 L88 54 L99 66",
    "M50 50 L68 88 L76 99",
    "M50 50 L24 84 L8 96",
    "M50 50 L12 46 L2 36",
    "M32 28 L64 26 L74 52 L58 76 L30 70 Z",
  ];
  const shardPolys = [
    { pts: "50,50 22,14 50,8", dx: -3.5, dy: -4.5, r: -4 },
    { pts: "50,50 78,16 96,42", dx: 4.5, dy: -3.2, r: 5 },
    { pts: "50,50 88,54 68,88", dx: 4.2, dy: 4.2, r: -3 },
    { pts: "50,50 24,84 12,46", dx: -4.4, dy: 3.4, r: 4 },
  ];
  return (
    <svg viewBox="0 0 100 100" preserveAspectRatio="none" style={{ position: "absolute", inset: 0, width: "100%", height: "100%", pointerEvents: "none" }}>
      {shards &&
        shardPolys.map((s, i) => (
          <polygon
            key={`s${i}`}
            points={s.pts}
            fill="rgba(244,242,238,0.34)"
            stroke={color}
            strokeWidth="1.2"
            transform={`translate(${s.dx * p}, ${s.dy * p}) rotate(${s.r * p} 50 50)`}
            opacity={p * 0.9}
          />
        ))}
      {cracks.map((d, i) => (
        <path key={i} d={d} fill="none" stroke={color} strokeWidth={i < 6 ? 1.8 : 1.1} strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - p} opacity={0.9} />
      ))}
    </svg>
  );
};

// ── 11. CornerWatermark ─────────────────────────────────────────────────────
// Полупрозрачные угловые звёзды Claude/логотипы для живой глубины фона (#05, #06, #07)
export const CornerWatermark: React.FC<{
  src?: string;
  corners?: ("tl" | "tr" | "bl" | "br")[];
  opacity?: number;
  size?: number;
}> = ({ src = "assets/stickers/claude_star3d.png", corners = ["tl", "br"], opacity = 0.16, size = 0.42 }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const s = size * W;
  const pos: Record<string, React.CSSProperties> = {
    tl: { left: -s * 0.28, top: -s * 0.22 },
    tr: { right: -s * 0.28, top: -s * 0.22 },
    bl: { left: -s * 0.28, bottom: -s * 0.18 },
    br: { right: -s * 0.28, bottom: -s * 0.18 },
  };
  return (
    <>
      {corners.map((c, idx) => (
        <div
          key={c}
          style={{
            position: "absolute",
            ...pos[c],
            width: s,
            opacity,
            filter: "grayscale(0.65)",
            transform: `rotate(${(idx % 2 === 0 ? 1 : -1) * f * 0.25}deg)`,
            pointerEvents: "none",
          }}
        >
          <Img src={staticFile(src)} style={{ width: "100%", height: "auto", display: "block" }} />
        </div>
      ))}
    </>
  );
};

// ── 12. LoadingBar ──────────────────────────────────────────────────────────
// Сверхчистый прогресс-бар «ЗАГРУЗКА... 62%» (#02)
export const LoadingBar: React.FC<{
  at: number; dur?: number; toPct?: number; x?: number; y: number; w?: number; label?: string; color?: string;
}> = ({ at, dur = 36, toPct = 100, x = 0.5, y, w = 0.72, label = "ЗАГРУЗКА...", color = CH.coral }) => {
  const f = useCurrentFrame();
  const { width: W, height: H } = useVideoConfig();
  const p = smoothOut(prog(f, at, dur));
  const pct = Math.round(toPct * p);
  return (
    <div
      style={{
        position: "absolute",
        left: x * W,
        top: y * H,
        width: w * W,
        transform: "translate(-50%, -50%)",
        opacity: map(f, [at - 2, at + 4], [0, 1], smooth),
      }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", fontFamily: FONT.mono.family, fontSize: H * 0.015, color: CH.muted, marginBottom: 8 }}>
        <span>{label}</span>
        <span style={{ color: CH.ink, fontWeight: 800 }}>{pct}%</span>
      </div>
      <div style={{ height: 10, borderRadius: 999, background: CH.soft, border: `1px solid ${CH.line}`, overflow: "hidden" }}>
        <div style={{ width: `${pct}%`, height: "100%", borderRadius: 999, background: color }} />
      </div>
    </div>
  );
};
