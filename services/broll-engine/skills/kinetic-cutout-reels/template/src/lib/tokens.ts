// Токены стиля: палитры луков и роли текста. Шрифты — из единой базы lib/fonts.ts.
// Луки — не жёсткие шаблоны, а наборы, которые можно смешивать (палитра одного + типографика другого и т.д.).
import { FONTS } from "./fonts";

// короткие имена семейств (для совместимости с примерами)
export const F = {
  sfPro: FONTS.sfPro.family,
  inter: FONTS.inter.family,
  interTight: FONTS.interTight.family,
  montserrat: FONTS.montserrat.family,
  montserratIt: FONTS.montserratIt.family,
  posterCyr: FONTS.posterCyr.family,
  fatal: FONTS.fatal.family,
  anton: FONTS.anton.family,
  bebasCyr: FONTS.bebasCyr.family,
  oswald: FONTS.oswald.family,
  poppins: FONTS.poppins.family,
  poppinsIt: FONTS.poppinsIt.family,
  arial: FONTS.arial.family,
  serif: FONTS.serif.family,
  script: FONTS.script.family,
  scriptCyr: FONTS.scriptCyr.family,
};

export type LookName = "A" | "B" | "C" | "D";

// Палитры (пипетка по референсам, references/style-rules.md §2)
export const LOOKS = {
  A: { bg: "#FDFDFD", bgWarm: "#DFDFD5", text: "#5E5E5E", textWarm: "#606059", dark: "#4A4A4A", light: "#CFCFCF", faint: "#E5E5E5", ink: "#000000" },
  B: { bg: "#EDEDED", bgEdge: "#D9D9D9", text: "#14161E", accent: "#E7460E", onAccent: "#FFFFFF", star: "#3FB8E8" },
  C: { bgCenter: "#E9E7E4", bgEdge: "#514E4B", text: "#2B2A26", red: "#A50D0E", redDeep: "#740A0B", green: "#4A523F", cream: "#E9E3D6", lime: "#8CB811", white: "#FDFDFD" },
  D: { bgLight: "#C6C6C6", bgDark: "#1E1E1E", black: "#060606", text: "#0B0B0B", textOnDark: "#D8D8D8", red: "#E0161E", green: "#3F8F2A" },
} as const;

// Роли текста: font-size в долях высоты кадра H (откалибровано по ширине строк референсов).
// В Word шрифт без кириллицы автоматически заменяется кириллическим аналогом той же роли (lib/fonts.ts).
export const TYPE = {
  A: {
    base: { family: F.sfPro, weight: 500, size: 0.028, track: -0.01 },
    accent: { family: F.inter, weight: 700, size: 0.066, track: -0.015 },
    caps: { family: F.inter, weight: 700, size: 0.06, track: 0.05 },
    micro: { family: F.sfPro, weight: 500, size: 0.015, track: 0 },
  },
  B: {
    base: { family: F.interTight, weight: 700, size: 0.027, track: -0.03 },
    accent: { family: F.interTight, weight: 700, size: 0.096, track: -0.045 },
    micro: { family: F.interTight, weight: 600, size: 0.019, track: -0.02 },
  },
  C: {
    base: { family: F.montserratIt, weight: 800, size: 0.026, track: -0.01 },
    accent: { family: F.posterCyr, weight: 900, size: 0.13, track: 0 },
    accentAlt: { family: F.anton, weight: 400, size: 0.13, track: 0 },
    label: { family: F.poppins, weight: 600, size: 0.031, track: 0 },
    money: { family: F.serif, weight: 800, size: 0.075, track: 0 },
  },
  D: {
    script: { family: F.script, weight: 400, size: 0.09, track: 0 },
    base: { family: F.poppins, weight: 600, size: 0.04, track: -0.01 },
    accent: { family: F.poppins, weight: 700, size: 0.052, track: -0.01 },
  },
} as const;
