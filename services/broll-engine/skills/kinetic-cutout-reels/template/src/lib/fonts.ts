// Единая база шрифтов стиля. Локальные (из системы пользователя) копируются в public/fonts скриптом setup,
// открытые грузятся из Google Fonts. У каждого семейства отмечено, есть ли кириллица: если в тексте кириллица,
// а у шрифта её нет, pickFont() автоматически берёт кириллический аналог той же роли.
import { continueRender, delayRender, staticFile } from "remotion";
import { loadFont as inter } from "@remotion/google-fonts/Inter";
import { loadFont as interTight } from "@remotion/google-fonts/InterTight";
import { loadFont as montserrat } from "@remotion/google-fonts/Montserrat";
import { loadFont as oswald } from "@remotion/google-fonts/Oswald";
import { loadFont as poppins } from "@remotion/google-fonts/Poppins";
import { loadFont as greatVibes } from "@remotion/google-fonts/GreatVibes";
import { loadFont as marck } from "@remotion/google-fonts/MarckScript";
import { loadFont as playfair } from "@remotion/google-fonts/PlayfairDisplay";
import { loadFont as bebas } from "@remotion/google-fonts/BebasNeue";
import { loadFont as anton } from "@remotion/google-fonts/Anton";
import { loadFont as firaXC } from "@remotion/google-fonts/FiraSansExtraCondensed";
import { LOCAL_FONTS } from "../fontManifest";

const cyr = { subsets: ["latin", "cyrillic"] as any };
const lat = { subsets: ["latin"] as any };

// Google Fonts — всегда доступны (нужен интернет при рендере)
const G = {
  inter: inter("normal", { weights: ["400", "500", "600", "700", "800"], ...cyr }).fontFamily,
  interTight: interTight("normal", { weights: ["500", "600", "700", "800"], ...cyr }).fontFamily,
  montserrat: montserrat("normal", { weights: ["500", "700", "800", "900"], ...cyr }).fontFamily,
  montserratIt: montserrat("italic", { weights: ["700", "800"], ...cyr }).fontFamily,
  oswald: oswald("normal", { weights: ["500", "600", "700"], ...cyr }).fontFamily,
  poppins: poppins("normal", { weights: ["500", "600", "700"], ...lat }).fontFamily,
  poppinsIt: poppins("italic", { weights: ["700"], ...lat }).fontFamily,
  bebas: bebas("normal", { weights: ["400"], ...lat }).fontFamily,
  anton: anton("normal", { weights: ["400"], ...lat }).fontFamily,
  firaXC: firaXC("normal", { weights: ["800", "900"], ...cyr }).fontFamily,
  greatVibes: greatVibes("normal", { weights: ["400"], ...lat }).fontFamily,
  marck: marck("normal", { weights: ["400"], ...cyr }).fontFamily,
  playfair: playfair("normal", { weights: ["700", "800"], ...cyr }).fontFamily,
};

// Локальные шрифты из public/fonts (список генерирует setup → src/fontManifest.ts)
const L: Record<string, string> = {};
if (LOCAL_FONTS.length > 0 && typeof FontFace !== "undefined" && typeof document !== "undefined") {
  for (const f of LOCAL_FONTS) {
    const h = delayRender(`font-${f.key}`);
    const face = new FontFace(f.family, `url(${staticFile(`fonts/${f.file}`)})`, { weight: f.weight ?? "400", style: f.style ?? "normal" });
    face.load().then((loaded) => { (document.fonts as any).add(loaded); continueRender(h); }).catch(() => continueRender(h));
    L[f.key] = f.family;
  }
}
const has = (k: string) => k in L;

export type FontFace = { family: string; weight: number; cyr: boolean; note: string; italic?: boolean };
// База: ключ → семейство. Если локального файла нет — подставляется ближайший открытый аналог.
export const FONTS: Record<string, FontFace> = {
  sfPro: has("sfPro") ? { family: L.sfPro, weight: 400, cyr: true, note: "SF Pro Display — чистый гротеск (R1/R2)" } : { family: G.inter, weight: 400, cyr: true, note: "Inter вместо SF Pro" },
  inter: { family: G.inter, weight: 500, cyr: true, note: "Inter — база R1, близок к SF Pro" },
  interTight: { family: G.interTight, weight: 700, cyr: true, note: "Inter Tight — плотный гротеск R3" },
  montserrat: { family: G.montserrat, weight: 800, cyr: true, note: "Montserrat — жирные связки" },
  montserratIt: { family: G.montserratIt, weight: 800, cyr: true, italic: true, note: "Montserrat ExtraBold Italic — связки R5" },
  posterCyr: { family: G.firaXC, weight: 900, cyr: true, note: "Fira Sans Extra Condensed Black — узкий плакатный с кириллицей, бесплатный (OFL). По умолчанию для плаката на русском" },
  // Fatal — только если у пользователя есть лицензия и он сам попросил (trial нельзя в коммерческих роликах)
  fatal: has("fatal") ? { family: L.fatal, weight: 700, cyr: true, note: "Fatal Bold — узкий плакатный, только капс (нужна лицензия)" } : { family: G.firaXC, weight: 900, cyr: true, note: "Fira Sans Extra Condensed Black вместо Fatal" },
  anton: has("anton") ? { family: L.anton, weight: 400, cyr: false, note: "Anton — узкий плакат R4/R5" } : { family: G.anton, weight: 400, cyr: false, note: "Anton (Google)" },
  bebasCyr: has("bebasCyr") ? { family: L.bebasCyr, weight: 400, cyr: true, note: "Bebas Neue Cyrillic — узкий плакат с кириллицей" } : { family: G.oswald, weight: 700, cyr: true, note: "Oswald вместо Bebas Cyrillic" },
  bebas: { family: G.bebas, weight: 400, cyr: false, note: "Bebas Neue — цифры-счётчики R6" },
  oswald: { family: G.oswald, weight: 700, cyr: true, note: "Oswald — узкий с кириллицей" },
  poppins: { family: G.poppins, weight: 600, cyr: false, note: "Poppins — плашки R4, жирный R7" },
  poppinsIt: { family: G.poppinsIt, weight: 700, cyr: false, italic: true, note: "Poppins Bold Italic — R7 «his hook.»" },
  arial: has("arial") ? { family: L.arial, weight: 400, cyr: true, note: "Arial — нейтральный системный" } : { family: "Arial, Helvetica, sans-serif", weight: 400, cyr: true, note: "Arial (системный)" },
  arialBold: has("arialBold") ? { family: L.arialBold, weight: 700, cyr: true, note: "Arial Bold" } : { family: "Arial, Helvetica, sans-serif", weight: 700, cyr: true, note: "Arial Bold (системный)" },
  serif: { family: G.playfair, weight: 800, cyr: true, note: "Playfair Display — деньги/цифры-антиква R4" },
  script: { family: G.greatVibes, weight: 400, cyr: false, note: "Great Vibes — рукописный R7" },
  scriptCyr: { family: G.marck, weight: 400, cyr: true, note: "Marck Script — рукописный с кириллицей" },
  sloop: has("sloop") ? { family: L.sloop, weight: 400, cyr: false, note: "Sloop Script — каллиграфия" } : { family: G.greatVibes, weight: 400, cyr: false, note: "Great Vibes вместо Sloop" },
  segoeScript: has("segoeScript") ? { family: L.segoeScript, weight: 700, cyr: true, note: "Segoe Script Bold — рукописный с кириллицей" } : { family: G.marck, weight: 400, cyr: true, note: "Marck Script вместо Segoe Script" },
};

// Кириллический аналог для каждого латинского шрифта (та же роль)
const CYR_FALLBACK: Record<string, string> = { anton: "posterCyr", bebas: "bebasCyr", poppins: "montserrat", poppinsIt: "montserratIt", script: "scriptCyr", sloop: "segoeScript" };

const hasCyr = (s: string) => /[а-яёіїєґ]/i.test(s);
export const pickFont = (key: string, text: string): FontFace => {
  const f = FONTS[key] ?? FONTS.inter;
  if (hasCyr(text) && !f.cyr) return FONTS[CYR_FALLBACK[key] ?? "inter"];
  return f;
};

// Для компонента Word: по имени семейства находит запись базы и, если в тексте кириллица, а шрифт без неё, — подменяет
export const cyrSafe = (family: string, weight: number, text: string): { family: string; weight: number; italic?: boolean } => {
  const key = Object.keys(FONTS).find((k) => FONTS[k].family === family);
  if (!key) return { family, weight };
  const f = pickFont(key, text);
  return f.family === family ? { family, weight, italic: FONTS[key].italic } : { family: f.family, weight: f.weight, italic: f.italic };
};
