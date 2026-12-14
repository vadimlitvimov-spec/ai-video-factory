# Визуал: что нужно и как получить

## Что используется в стиле (style-rules §3)
Вырезанные предметы (cut-out) с мягкой тенью, вырезанные люди (часто ч/б), силуэты-иллюстрации, объёмные логотипы и иконки, UI-скриншоты, иногда полноэкранные кинокадры (луки B, C). Генерируй только то, что реально нужно сцене. Сначала проверь, что сцена по §8 требует предмет (оценочные и эмоциональные фразы идут без картинки). Типы из таблицы §3.1 — проверенная база; другой тип визуала допустим, если он нужен сцене и не ломает стиль (SKILL.md, принцип 7).

Источники по порядку предпочтения:
1. Материалы пользователя (фото, логотипы, скриншоты продукта).
2. Интернет — готовые материалы, если они подходят лучше генерации (реальный предмет, логотип, иконка, стоковое фото или видео). Подробно — раздел «Материалы из интернета» ниже.
3. Генерация в Google Flow (labs.google/flow) — только в Chrome пользователя через Claude in Chrome, если он там залогинен. Ничего не регистрировать, не покупать, не подключать платные тарифы. Если Chrome не подключён или нет входа — остановиться и сказать пользователю.
4. Простая графика кодом (декор, сетки, дуги, плашки) — уже есть в `lib/`.

## Материалы из интернета
Где искать (бесплатно и можно использовать в коммерческих роликах):
- **Иконки:** Iconify (icon-sets.iconify.design — поиск сразу по сотням наборов), Lucide, Tabler Icons, Phosphor, Material Symbols. Скачивай SVG — их можно перекрасить в цвета лука и анимировать кодом. У каждого набора своя лицензия: бери MIT / Apache / ISC / OFL / CC0, наборы с CC BY — только с указанием автора в `ASSETS.md`.
- **Стоковые фото и видео:** Pexels, Unsplash, Pixabay (свободная лицензия, указание автора не обязательно). Для архивных и исторических фото — Wikimedia Commons и Library of Congress: только файлы с пометкой public domain / CC0 / CC BY (с автором).
- **PNG-предметы без фона:** ищи сначала на стоках выше и вырезай `cutout.mjs`. Сайты-«PNG-помойки» с неясной лицензией не используй.
- **Логотипы брендов** — только когда фраза прямо называет бренд, с официального сайта/пресс-кита или Wikimedia Commons, без искажений и без намёка, что бренд спонсор ролика.

Правила:
- Не бери: файлы с водяными знаками, превью платных стоков (Shutterstock, Getty, iStock, Adobe Stock), картинки из поиска Google без понятной лицензии, кадры из чужих роликов и фильмов, чужие фото людей из соцсетей.
- Скачивание файлов — с разрешения пользователя: один раз за ролик спроси «можно скачивать иконки и стоки с [список сайтов]?». Ничего не регистрируй и не покупай; если сайт требует вход или оплату — ищи на другом.
- Стиль важнее «первого попавшегося»: стоковое фото должно подходить под лук (свет, цвет, ракурс, фон). Если не подходит — обработай (ч/б, контраст, зерно по луку) или возьми другой источник.
- Каждый файл — в `assets/web/` под понятным именем и строкой в `assets/flow/ASSETS.md`: файл, ссылка на страницу источника, автор, лицензия, для какой сцены.

## Промпты для Flow — только подробные (60–150 слов, на английском)
Короткие промпты вида «coffee cup» запрещены. Каждый промпт описывает:
1. Объект: что именно, детали (материал, форма, состояние, возраст, одежда).
2. Стиль и эпоху: студийный предметный снимок / архивное фото / 3D-рендер, десятилетие, плёнка или цифра.
3. Цвет: ч/б, сепия или цвет, конкретные HEX из палитры лука (`tokens.ts` → `LOOKS`).
4. Свет: направление, мягкость, контраст (в референсах — мягкий свет из окна сверху-слева).
5. Ракурс и кадрирование: объект по центру, ≈50–55 % высоты, большие поля.
6. Фон: **сплошной хромакей #00FF00**, без градиента, пола, падающей тени и зелёных рефлексов — под вырезку.
7. Фактура и дефекты, если они нужны луку (зерно для D и т. п.).
8. Формат: 1:1 (объект) или 9:16 (фон/кадр), высокое разрешение.
9. Чего не должно быть: текст, логотипы, водяные знаки, руки, лишние предметы, современные детали в архивном и т. п.
10. Для видео ещё: длительность, что и как движется, движение камеры, скорость.

Образец (сработал с первой попытки):
> Studio product cut-out photograph of a single classic plain ceramic coffee cup on a matching round saucer, filled with dark black coffee, no steam. The cup is smooth, glossy, slightly off-white porcelain with a simple C-shaped handle pointing right, no decoration. Camera: three-quarter view from about 30 degrees above, object perfectly centered, occupying about 55 percent of the frame height, generous empty margin on every side. Style: clean contemporary commercial still life, 2020s, medium-format digital, tack sharp. Color: nearly monochrome, neutral cool greys and off-white (#FDFDFD to #5E5E5E), coffee near black, no warm or yellow tint. Lighting: soft large window light from the upper left, gentle gradients, medium-low contrast. Background: perfectly flat uniform pure chroma green (#00FF00), no gradient, no floor, no cast shadow, no reflections of green on the porcelain. Format: 1:1 square, high resolution. Must not contain: any text, logos, watermarks, spoon, hands, people, extra objects, patterns, steam, table surface.

## Работа во Flow
- Режим «Изображение», формат 1:1 для объектов, ×2 варианта на промпт: выбрать лучший. Не генерировать про запас, максимум 3 попытки на объект. Если не вышло — записать в отчёт.
- Скачивание: пользователь разрешил загрузки с Flow (кнопка «Скачать» → 1K, или 2K, если это бесплатно). Файл уходит в папку загрузок Chrome — её путь виден в `Preferences` профиля (`download.default_directory`). Перенеси файл в `assets/flow/` проекта под понятным именем.
- Запасной путь, если загрузки всё же блокируются: в странице сделать `URL.createObjectURL` из картинки, показать её во весь экран поверх страницы и снять инструментом `zoom` с `save_to_disk` и `scale: 1`. Получится ≈945 px, этого хватает для объекта до ~60 % ширины кадра 1080.
- После генерации: `node <skill>/scripts/cutout.mjs raw.png public/assets/имя.png` — хромакей, обрезка по альфе, контрольный кадр на белом и тёмном фоне. Посмотри контроль: нет ли зелёной каймы и дыр.
- Веди список в `assets/flow/ASSETS.md`: файл, полный текст промпта, для какой сцены, номер попытки.
- Сравни полученное с типом визуала из style-rules (ч/б или цвет, тень, материал). Тень добавляет компонент `Cutout`, генерировать её не нужно.


---

## Дополнение v2.0 (стандарт нашего канала + реальные вставки из топ-10 @InsiderForce)

### 1. Живые 2× Retina-скриншоты (`scripts/capture.mjs`)
Вместо мыльных нарезок из донора и выдуманных карточек снимай реальные страницы в 2× Retina через встроенный Chrome Headless Shell:
- **GitHub (без простыни README, в тёмной теме, со звёздами и деревом папок):**
  ```bash
  node scripts/capture.mjs --github owner/repo --out public/assets/real/github.png
  ```
- **Официальный сайт / интерфейс продукта:**
  ```bash
  node scripts/capture.mjs --url https://ecc.tools --out public/assets/real/site.png
  ```
- **Мобильный экран для `<PhoneFrame>`:**
  ```bash
  node scripts/capture.mjs --url https://app.example.com --mobile --out public/assets/real/mobile.png
  ```
- **v3.0 — Длинная страница под плавный скролл в `<LiveWebShot>`:**
  ```bash
  node scripts/capture.mjs --url https://site.com --full --out public/assets/real/site_full.png
  ```
- **v3.0 — Крупный срез статистики GitHub (звёзды + релизы под `<TextHighlight>`):**
  ```bash
  node scripts/capture.mjs --github-stats lyogavin/airllm --out public/assets/real/gh_stats.png
  ```
- **v3.0 — Страница реальных звёзд GitHub (аватарки разработчиков):**
  ```bash
  node scripts/capture.mjs --stargazers owner/repo --out public/assets/real/stargazers.png
  ```
Промо-баннеры и cookie-плашки прячутся автоматически (отключить — `--no-clean`). Всегда проверяй снятый PNG глазами (`read_file`).

### 2. Официальные векторные логотипы (`scripts/icons.mjs`)
Не рисуй логотипы на глаз — качай официальные SVG с Simple Icons прямо в `src/lib/BrandIcons.tsx`:
```bash
node scripts/icons.mjs . claude anthropic github supabase vercel railway openai cursor
```

### 3. Белые вырубные стикеры и генерация предметов (`image-generator` + `scripts/sticker.mjs`)
Наши 11 поз краба Clawd и 3D-звёздочка Claude уже готовы в `template/public/assets/stickers/` — краба заново не генерируй.
Для **2–4 конкретных физических предметов** из сценария (например: стопка PDF-документов, плашка ОЗУ, NVMe SSD, стек видеокарт, 3D-сцена/куб, штекер MCP, ноутбук):
1. Вызови встроенного субагента `image-generator` с чётким студийным промптом на английском:
   - 1 конкретный предмет по центру (55–65 % высоты), три четверти сверху, сочный реалистичный студийный 3D/фото-рендер;
   - **строго сплошной чистый белый фон (`pure solid #FFFFFF white background`)**, **без пола, без падающей тени, без текста, без букв, без водяных знаков и без рук**.
2. Сразу прогони полученную картинку через `scripts/sticker.mjs` (убирает белый фон по краям и добавляет чистую белую вырубную обводку `16 px`):
```bash
node <skill>/scripts/sticker.mjs raw.png public/assets/stickers/item_sticker.png --outline 16
node <skill>/scripts/sticker.mjs speaker.jpg public/assets/stickers/speaker.png --circle --bw
```
3. Проверь готовый `item_sticker.png` глазами (`read_file`): нет ли грязного фона, обрезанных краёв или кривого текста. Неудачные бытовые фото с вебкамеры не используй — лучше краб Clawd + официальный логотип.
