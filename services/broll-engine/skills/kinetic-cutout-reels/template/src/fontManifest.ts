// Перезаписывается scripts/setup.mjs: локальные шрифты, найденные в системе и скопированные в public/fonts.
// Пусто = используются только открытые аналоги из Google Fonts (см. lib/fonts.ts).
export const LOCAL_FONTS: { key: string; family: string; file: string; weight?: string; style?: string }[] = [];
