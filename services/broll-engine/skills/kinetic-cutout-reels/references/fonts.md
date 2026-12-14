# База шрифтов

Один источник: `template/src/lib/fonts.ts` (`FONTS`). Роли текста (`TYPE` в `lib/tokens.ts`) ссылаются на эту базу.
`scripts/setup.mjs` ищет локальные шрифты в системе (Windows: `C:\Windows\Fonts` и `%LOCALAPPDATA%\Microsoft\Windows\Fonts`; macOS: `~/Library/Fonts`, `/Library/Fonts`), копирует их в `public/fonts` и пишет `src/fontManifest.ts`. Если файла нет, подставляется ближайший открытый аналог из Google Fonts, и ролик всё равно соберётся.

Лицензионные шрифты (SF Pro Display, Fatal) в скилл **не вложены** и берутся только с компьютера пользователя. По умолчанию везде стоят бесплатные шрифты. Плакатный шрифт на русском по умолчанию — `posterCyr` (Fira Sans Extra Condensed Black, OFL). Fatal используй, только если пользователь сам попросил и у него есть лицензия: trial-версию нельзя в коммерческих роликах.

| Ключ | Шрифт | Кириллица | Источник | Для чего (где было в референсах) |
|---|---|---|---|---|
| `sfPro` | SF Pro Display | да | локальный → иначе Inter | база «чистого гротеска», мелкие связки (R1, R2) |
| `inter` | Inter | да | Google | база/акцент лука A (R1) |
| `interTight` | Inter Tight | да | Google | плотный гротеск с отрицательным трекингом (R3) |
| `montserrat` | Montserrat 500–900 | да | Google | жирные связки, плашки на русском |
| `montserratIt` | Montserrat ExtraBold Italic | да | Google | мелкие связки над плакатом (R5 «This», «Just to») |
| `posterCyr` | Fira Sans Extra Condensed Black | да | Google (OFL) | узкий плакатный гигант на русском — **по умолчанию** (лук C) |
| `fatal` | Fatal Bold | **да**, только капс | локальный, нужна лицензия → иначе Fira Sans Extra Condensed | только по просьбе пользователя |
| `anton` | Anton | нет | локальный/Google | узкий плакат (R4, R5) на латинице |
| `bebasCyr` | Bebas Neue Cyrillic | да | локальный → иначе Oswald | узкий капс с кириллицей, цифры |
| `bebas` | Bebas Neue | нет | Google | цифры-счётчики (R6) |
| `oswald` | Oswald | да | Google | узкий жирный с кириллицей, счётчики на русском |
| `poppins` / `poppinsIt` | Poppins / Bold Italic | нет | Google | плашки (R4), жирный и курсив (R7 «his hook.») |
| `arial` / `arialBold` | Arial | да | системный | нейтральный запасной, служебные подписи |
| `serif` | Playfair Display 700–800 | да | Google | деньги-антиква (R4 «$250») |
| `script` | Great Vibes | нет | Google | рукописный (R7 «Alex Hormozi's») |
| `scriptCyr` | Marck Script | да | Google | рукописный с кириллицей |
| `sloop` | Sloop Script | нет | локальный | каллиграфия на латинице |
| `segoeScript` | Segoe Script Bold | да | локальный | рукописный жирный с кириллицей |

## Кириллица: автоматическая подмена
`Word` вызывает `cyrSafe()`: если в слове есть кириллица, а у шрифта её нет, берётся аналог той же роли. Не нужно вручную держать два набора токенов.

| Латинский шрифт | → на русском |
|---|---|
| anton | posterCyr (Fira Sans Extra Condensed Black) |
| bebas | bebasCyr |
| poppins / poppinsIt | montserrat / montserratIt |
| script | scriptCyr (Marck) |
| sloop | segoeScript |

## Как выбирать
- **Пара на экране — ровно две роли:** мелкая нейтральная связка + тяжёлое крупное ключевое слово (style-rules §1.1). Три гарнитуры в кадре — уже шум.
- Чистый, «умный», спокойный тон → `sfPro`/`inter` (лук A). Энергичный, журнальный → `interTight` bold с отрицательным трекингом (B). Громко, «плакат», деньги, цифры → `posterCyr`/`anton` + `montserratIt` (C). Личность, имя, «рукой» → `script`/`scriptCyr` + `poppins`/`montserrat` (D).
- Деньги и числа можно набрать антиквой (`serif`) или узким капсом (`posterCyr`, `bebasCyr`, `oswald`). Для бегущего счётчика бери узкий капс: цифры в нём одинаковой ширины.
- Пользователь может дать свой шрифт: положи файл в `public/fonts`, добавь строку в `src/fontManifest.ts` и ключ в `FONTS` (с отметкой `cyr`).
- Проверка: `node render.mjs FontSpecimen` — все шрифты базы на строке «Кофе 90 минут · Coffee $250».
