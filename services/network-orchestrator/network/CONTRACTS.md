# Сеть аккаунтов — договорённости между модулями (CONTRACTS)

Составлено 12.10.2026 проверяющим (Claude). Это закон для всех задач сборки: имена функций, поля, состояния и пути
ниже меняет только проверяющий. Если договорённости не хватает — сделай самый простой вариант, совместимый с этим
файлом, и опиши его в своём `report.md` в разделе «Вопросы к договорённостям».

## 1. Что строим и что решил владелец

Конвейер сам ведёт сеть аккаунтов на тему ИИ: подбирает доноров, делает по ним карусели и ролики существующими
режимами, распределяет по аккаунтам, выкладывает в Instagram и YouTube в своё время, следит за сбоями и лимитами,
пишет владельцу в Telegram. Владелец ничего не проверяет и не утверждает.

Решения владельца (11–12.10.2026):
- Пилот: **один аккаунт** (героиня @demo_creator, все её 15 фото-паков), тестовые Instagram и YouTube.
  Потом подключатся до 10 аккаунтов — всё строим сразу под много аккаунтов.
- Расписание пилота (по Москве, UTC+3): **карусель в 12:00, ролик в 18:00**.
- Instagram: карусель (слайды — mp4 по 12 с, 1080×1350) и рилс (ролик). **YouTube: только Shorts** (ролик);
  записи с картинками пока не делаем.
- Доноры: 5 русских каналов → карусели; 10 зарубежных (английские, испанский, французский) → ролики.
  Каждый донор используется один раз во всей сети. На одном аккаунте в один день карусель и ролик не про одно и
  то же; общая тема — только с разными инструментами.
- Публикация — решение владельца от 17.10.2026: только официальные API. Instagram — приложение Meta
  «Comment DM Test» (Instagram Login, graph.instagram.com; видео Meta забирает по публичной ссылке
  `instagram_public_media_base_url`, Caddy media.147-45-242-178.sslip.io), YouTube — Data API. Браузерный
  маршрут 13.10 отменён, AdsPower удалён с сервера 17.10. Имена функций и состояния реестра сохраняются.
- Автодирект по кодовому слову — решение владельца от 17.10.2026: программа `/opt/instagram-comment-dm` (вебхук,
  отвечает сразу, под комментарием «Отправила в директ»). После выкладки в Instagram с `word` сеть пишет правило
  в `/etc/instagram-comment-dm/network-rules.json` (`network/dm_rules.py`, ссылки из `out/gift.md`); свой опрос
  `net autoreply` для Instagram выключен (`autoreply_instagram: false` в config.json). Аккаунт должен быть
  подключён к программе (токен, вебхук), иначе событие `autoreply_failed`.
- Выкладывается только то, что прошло все проверки своего режима. Не прошло после повторов — не выходит,
  владельцу сообщение.
- Telegram-бот: сбой, недельный лимит ChatGPT ≥ 85 %, кончаются кредиты HeyGen/ElevenLabs, воркер озвучки не
  отвечает, публикация не прошла; утренняя сводка.
- Очистка раз в 2 дня: тяжёлые файлы уже **выложенных** выпусков; текст, подарок, подпись, статистика, реестр
  остаются. Невыложенное не трогать.

## 2. Где что лежит

Репозиторий сборки (ваша рабочая копия — его копия):
```
network/                новый пакет (импорт: from network import common, registry, …)
  CONTRACTS.md          этот файл
  common.py registry.py accounts.py ai.py      фундамент (готов, тесты в network/tests/test_foundation.py)
  platforms/__init__.py platforms/fake.py      точка подключения площадок (готово)
  tests/                тесты: network/tests/test_<модуль>.py, unittest, без сети
bin/net                 вход командной строки (задача cli-systemd)
deploy/                 systemd-юниты и установка (задача cli-systemd)
docs/                   инструкции владельцу и требования площадок (задача owner-guides)
carousel/               копия /opt/video-factory-carousel (код без медиа)
own-broll/              копия /opt/video-factory-own-broll (код без медиа)
controlroom/            копия /opt/video-factory/app/controlroom (панель, FastAPI + web/)
scout/                  копия /opt/video-factory-scout (старый подбор доноров по подпискам — образец)
```

На сервере после установки (пути — в `network/common.py`, каждый переопределяется переменной окружения для
тестов: `NET_DATA`, `NET_SECRETS`, `NET_CAROUSEL_JOBS`, `NET_OBR_JOBS`, `NET_PHOTO_PACKS`, `NET_CAROUSEL_BIN`,
`NET_OBR_BIN`, …):
```
/opt/video-factory-network/            код (network/, bin/net)
/srv/video-factory/network/            данные (root:factory, панель читает)
  accounts.json                        карточки аккаунтов
  config.json                          настройки (каналы доноров, сроки, параллельность) поверх DEFAULT_CONFIG
  registry.sqlite                      реестр (доноры, выпуски, публикации, статистика, события, ответы)
  state/limits.json                    показания лимитов (задача monitors)
  state/providers.json                 кредиты HeyGen/ElevenLabs и воркер озвучки (задача provider-credits)
  plans/<YYYY-MM-DD>.json              план дня (задача planner)
  releases/<release_id>/               бриф, подготовленные к площадкам файлы, квитанции публикаций
  logs/                                журналы (ai/, tick.log …)
/var/lib/video-factory/network-secrets/   секреты (root 0700): telegram.json, instagram-app.json,
                                          google-client.json, instagram/<account>.json, youtube/<account>.json
```
Режимы, которыми пользуемся (не переписываем их, только подключаем):
- карусели: `/opt/video-factory-carousel` — `bin/carousel start <url> [slug]` (root), заказы
  `/srv/video-factory/projects/carousel-mode/jobs/<slug>/` (`job.json` state: new → … → `rendered` → `done`;
  сбой — `stuck`; готовое — `out/slide-NN.mp4`, `out/slide-NN.png`, `out/caption.md`, `out/gift.md`);
- ролики: `/opt/video-factory-own-broll` — `own-broll start --url URL [--slug S] [--look-id] [--voice-id]
  [--notes-stdin]` (root, очередь на 2 заказа), заказы `/srv/video-factory/projects/own-broll-mode/jobs/<slug>/`
  (выдача `delivery/final.mp4`, `delivery/final-x1.15.mp4`, `delivery/review.json`). Публикуем **×1.15**.

## 3. Карточка аккаунта (`accounts.json`)

```json
{"accounts": [{
  "id": "miss",                         // [a-z0-9][a-z0-9-]{1,31}
  "status": "pilot",                    // pilot | live | paused (paused — ничего не планируем)
  "title": "Мисс — пилот",              // для панели
  "nick": "demo_creator",            // без @; на слайдах «@nick»
  "bio": "блог про ИИ-инструменты\nпростым языком",   // строка подвала слайда, \n — перенос
  "photo_packs": "*",                   // "*" = все готовые паки (layout.json ready) или список id паков
  "heygen_look_id": null,               // null = как сейчас по умолчанию в own-broll
  "voice_id": null,                     // null = общий голос по умолчанию
  "timezone": "Europe/Moscow",
  "schedule": {"carousel": "12:00", "video": "18:00"},
  "hashtags": [],                       // добавляются к подписи, если их там ещё нет
  "platforms": {
    "instagram": {"enabled": false, "username": null, "user_id": null, "formats": ["carousel", "reels"]},
    "youtube":   {"enabled": false, "handle": null, "channel_id": null, "formats": ["shorts"]}
  }
}]}
```
`enabled: false` — площадка не подключена (нет токена): выпуск делается, но не выкладывается (состояние `held`).
Функции — `network/accounts.py`: `load()`, `get(id)`, `active()`, `validate(card) -> [ошибки]`,
`packs(card) -> [id паков]`, `formats(card, kind) -> [(platform, format)]`.

## 4. Реестр (`registry.sqlite`, `network/registry.py`)

Схема — в `registry.py` (`SCHEMA`). Коротко:
- `donors` — id `yt:<video_id>`; kind `carousel|video` (что из него делаем); status:
  `candidate` (собран) → `screened` (оценён) → `picked` / `reserve` (на день `picked_for`) → `used` (`used_by` =
  release id) | `rejected` | `failed` (заказ по нему не вышел). Поля оценки: `score`, `verdict`, `topic`, `tools`
  (JSON-список), `card` (JSON).
- `releases` — один выпуск = один материал одного аккаунта: id `YYYYMMDD-<account>-<kind>`; `slot_at` (время
  публикации, UTC ISO), `start_at` (когда начать делать), `donor_id`, `state` (раздел 5), `order_mode`
  (`carousel|own-broll`), `order_slug`, `attempts`, `fallbacks`, `topic`, `tools`, `out` (JSON: файлы режима),
  `prepared` (JSON: файлы и тексты для площадок), `error`.
- `publications` — выпуск × площадка × формат (`instagram:carousel`, `instagram:reels`, `youtube:shorts`):
  state `pending → publishing → published | failed | skipped`; `remote_id`, `permalink`, `published_at`,
  `attempts`, `next_try_at`, `error`, `receipt` (JSON), `word` (слово для автоответа), `cleaned_at`.
- `stats` — снимки метрик публикации (`metrics` JSON, `age_hours`).
- `channel_*` (19.10, `channel_stats.py`, раздел панели «Статистика»; таблицы создаёт сам модуль):
  `channel_state` (профиль, аудитория, последняя ошибка API), `channel_snapshots` (подписчики/подписки/посты
  каждый час), `channel_days` (метрики аккаунта по дням МСК, `final` через 3 дня), `channel_media` (каждый пост
  аккаунта, и выложенный руками: метрики, воронка автодиректа, превью `state/thumbs/<id>.jpg`, `publication_id`,
  `deleted_at`), `channel_media_snapshots` (история метрик поста). Пост пропал из полного списка аккаунта →
  публикация `skipped` «Пост удалён в Instagram» + событие `post_deleted`.
- `events` — события для бота и панели: `kind`, `level` (`info|warn|error`), `message` (по-русски, для
  владельца), `account`, `release_id`, `data`, `dedup`, `notified_at`.
- `replies` — на какие комментарии уже ответили (автоответ).
- `kv` — мелкие состояния модулей (ключ → JSON).

Пользуйся функциями `registry.py`, не пиши SQL к чужим таблицам в обход них. Нужна новая функция — допиши её в
**своём** модуле поверх `registry.connect()` и упомяни в report.md.

События (`registry.emit(kind, message, level=…, account=…, release_id=…, dedup=…, **data)`), кто пишет:

| kind | level | кто | когда |
|---|---|---|---|
| `donor_shortage` | warn | planner | на день не хватило доноров |
| `order_failed` | error | producer | заказ не вышел после повтора и запасных доноров |
| `order_retry` | info | producer | повтор / запасной донор |
| `order_late` | warn | producer | к slot_at - 10 мин не готово |
| `published` | info | publisher | вышло (ссылка) |
| `publish_failed` | error | publisher | площадка отказала после повторов |
| `held_no_access` | info | publisher | готово, но площадка не подключена |
| `limit_high` | warn | monitors | недельный лимит ChatGPT ≥ 85 % (раз за окно) |
| `disk_low` | warn | monitors | свободно < 15 ГБ |
| `order_stuck` | warn | monitors | заказ режима висит без движения > 40 мин |
| `heygen_low` / `elevenlabs_low` | warn | provider-credits | кредитов меньше чем на 3 дня |
| `voice_worker_down` | error | provider-credits | воркер озвучки молчит > 15 мин при ждущем голосе |
| `token_expiring` / `token_invalid` | warn/error | auth | токен площадки истекает < 7 дней / не работает |
| `cleanup_done` | info | cleanup | сколько освобождено |
| `autoreply_failed` | warn | autoreply | не смог ответить на комментарий |

`notify` шлёт `warn`/`error` сразу (с `dedup` — не чаще раза в 6 ч на ключ), `info` — в утреннюю сводку.

## 5. Жизненный цикл выпуска (`releases.state`)

```
planned ─▶ starting ─▶ producing ─▶ produced ─▶ preparing ─▶ ready ─▶ publishing ─▶ published
   │           │            │                        │          │            └──▶ publish_failed
   │           └────────────┴──▶ failed              │          └──▶ held (нет подключённых площадок)
   └──▶ skipped (нет донора, аккаунт на паузе)       └──▶ failed (не подготовилось)
```
- **planner**: создаёт `planned` (донор выбран и помечен `used`, `start_at = slot_at − lead`), или `skipped`.
- **producer**: `planned` → `starting` → `producing` → `produced` | `failed`; повтор (resume) и запасной донор —
  его дело (`attempts`, `fallbacks`, донор неудачного заказа → `failed`).
  Заказ агента по скилу (`job.json → broll_skill`) без повтора и запасного донора: сразу `failed`, донор не списывается (владелец 01.11.2026).
- **publisher**: `produced` → `preparing` (media_prep + captions) → `ready` (создал строки publications для
  включённых площадок) или `held`; в `slot_at` (или сразу, если опоздали не больше чем на 6 ч) → `publishing` →
  `published` (хотя бы одна площадка вышла, остальные решены) | `publish_failed` (ни одна не вышла).
- Один процесс `net tick` (раз в минуту, под замком `common.lock('tick')`) вызывает `producer.tick(now)`, затем
  `publisher.tick(now)`.

## 6. Интерфейсы модулей (имена фиксированы)

```python
# network/donor_collect.py                     (задача donor-collect)
def collect(now=None) -> dict          # каналы из config['donor_channels'] → donors status candidate; итог-сводка
def main(argv) -> int                  # net donors collect

# network/donor_screen.py                      (задача donor-screen)
def screen(now=None, limit=None) -> dict   # candidate → screened (речь, оценка Codex через ai.ask)
def pick(date, now=None, daily=None) -> dict   # screened → picked/reserve на дату (daily или config['daily'])
def main(argv) -> int                      # net donors screen | net donors pick [--date]

# network/donor_feed.py                        (владелец 23.10: config donor_source = "feed")
def sync(date, now=None) -> dict           # take/maybe ленты доноров → screened; вчерашние непланированные — назад; варианты
def pick(date, now=None) -> dict           # sync + donor_screen.pick(норма = активные аккаунты) + подготовка Instagram

# network/topics.py                            (задача topics)
def normalize_tool(name: str) -> str
def conflicts(account_id, date, kind, topic, tools, conn=None) -> list[str]   # причины по-русски; [] = можно
def history_for_writer(account_id, days=30, conn=None) -> str                 # «что уже выходило» для сценариста
def brief(account: dict, kind: str, donor: dict, date: str, conn=None) -> str # текст брифа для режима
def record_from_job(release: dict) -> dict      # {'topic', 'tools'} по готовому тексту (slides.json / script)

# network/planner.py                           (задача planner)
def plan(date, now=None, accounts=None) -> list[dict]   # идемпотентно; пишет plans/<date>.json
def main(argv) -> int                                    # net plan [--date YYYY-MM-DD]

# network/producer.py                          (задача producer)
def tick(now=None) -> dict
# network/publisher.py                         (задача publisher)
def tick(now=None) -> dict

# network/media_prep.py                        (задача media-prep)
def prepare(release: dict, account: dict) -> dict
#   → {'instagram:carousel': {'items': [mp4…], 'cover': png}, 'instagram:reels': {'video': mp4, 'cover': jpg},
#      'youtube:shorts': {'video': mp4}} — только нужные выпуску форматы; файлы в releases/<id>/media/
# network/captions.py                          (задача captions)
def build(release: dict, account: dict) -> dict
#   → {'instagram:carousel': {'caption', 'word'}, 'instagram:reels': {'caption', 'word'},
#      'youtube:shorts': {'title', 'description', 'tags'}}
#   publisher кладёт в releases.prepared слияние: prepared[key] = {**media[key], **text[key]}
#   владелец 23.10: при `caption_agent: true` в config.json все подписи пишет агент подписей (caption_agent.py,
#   правила и образцы Жильникова — caption_role/), журнал releases/<id>/caption-agent.json; сбой → прежние
#   подписи и событие caption_agent_failed (warn). Shorts — без ссылок в описании, #Shorts первым хэштегом.

# network/platforms/instagram.py, network/platforms/youtube.py   (задачи publish-instagram, publish-youtube)
FORMATS: tuple
def publish(fmt: str, item: dict, account: dict, *, dry_run: bool = False) -> dict
#   item = release['prepared']['<platform>:<fmt>']
#   → {'ok': bool, 'remote_id': str|None, 'permalink': str|None, 'error': str|None, 'retryable': bool,
#      'receipt': dict}
def check_access(account: dict) -> dict      # {'ok': bool, 'error': str|None, 'expires_at': iso|None}
#   токены — только через network.auth; dry_run=True — ни одного сетевого запроса
#   (common.dry_run() включается переменной NET_DRY_RUN=1)

# network/auth.py                              (задача auth)
def token(platform: str, account_id: str) -> dict | None
def save_token(platform: str, account_id: str, data: dict) -> None
def refresh_all(now=None) -> list[dict]
def main(argv) -> int      # net auth instagram-url|instagram-code|youtube-url|youtube-code|status|refresh

# network/notify.py                            (задача notify)
def send(text: str, silent: bool = False) -> bool
def flush(now=None) -> int          # warn/error события → бот
def summary(date=None) -> str
def main(argv) -> int               # net notify | net notify summary | net notify test

# network/monitors.py                          (задача monitors)        → state/limits.json
def run(now=None) -> dict
# network/provider_credits.py                  (задача provider-credits) → state/providers.json
def run(now=None) -> dict
# network/cleanup.py                           (задача cleanup)
def plan(now=None) -> list[dict]; def apply(now=None) -> dict; def main(argv) -> int
# network/autoreply.py                         (задача autoreply)
def run_once(now=None) -> dict; def main(argv) -> int
# network/stats.py                             (задача stats)
def collect(now=None) -> dict; def main(argv) -> int
# network/channel_stats.py                     (19.10, раздел панели «Статистика»)
def collect(now=None) -> dict; def status() -> list[dict]; def main(argv) -> int   # net channels [status]
# network/cli.py                               (задача cli-systemd)
def main(argv=None) -> int          # bin/net → network.cli.main
```
Любой модуль с командой отдаёт `main(argv) -> int` и печатает JSON-итог (как `crs`/`obr`).

`state/limits.json` (monitors):
```json
{"at": "…", "codex": {"used_percent": 1, "window_minutes": 10080, "resets_at": "…", "ok": true},
 "disk": {"free_gb": 99.1, "used_percent": 48}, "orders": {"carousel_running": 1, "video_running": 0,
 "video_queued": 0, "stuck": [{"mode": "carousel", "slug": "…", "minutes": 52}]}}
```
`state/providers.json` (provider-credits):
```json
{"at": "…", "heygen": {"ok": true, "remaining": 123.0, "unit": "credits", "per_day": 10.0, "days_left": 12.3},
 "elevenlabs": {"ok": true, "remaining": 50000, "limit": 100000, "unit": "characters", "reported_at": "…"},
 "voice_worker": {"ok": true, "last_seen": "…", "age_minutes": 2, "waiting_jobs": 0}}
```

## 7. Подключение к режимам (флаги, которые добавляют задачи интеграции)

- Карусели (задача carousel-account): `carousel start <url> [slug] [--account ID] [--brief-file PATH]` и
  `crs new <slug> <url> [--account ID] [--brief-file PATH]`. В `job.json` появляются `account` и
  `brand: {"nick", "bio"}` (снимок карточки на момент заказа); фото-пак выбирается из `accounts.packs(card)`;
  бриф копируется в `notes/network-brief.md`. Без `--account` всё как раньше. Заявка панели
  `{"op": "start", "url": …, "account": "miss"}` (поле необязательное).
- Сценарист каруселей (задача carousel-writer) читает `notes/network-brief.md`, если он есть.
- Ролики (задача obr-account): `own-broll start --url URL [--slug S] [--account ID] [--notes-stdin]`: из карточки
  берутся `heygen_look_id`, `voice_id` (если не заданы явно), `job.json → account`; бриф идёт через
  `--notes-stdin` и должен доходить до сценариста лёгкого режима. Заявка панели — с полем `account`.
- Слаги заказов сети: `net-<release_id>` (например `net-20261013-miss-carousel`), запасной донор —
  `…-f1`, `…-f2`.

## 8. Расписание (systemd-таймеры, задача cli-systemd; время московское)

| что | когда |
|---|---|
| `net donors collect` + `net donors screen` | 03:00 |
| `net donors pick` + `net plan` (на сегодня) | 05:00 |
| `net tick` (producer + publisher) | каждую минуту |
| `net monitor` (monitors + provider-credits) + `net notify` | каждые 5 мин |
| `net autoreply` | каждые 5 мин |
| `net stats` | каждый час |
| `net channels` (статистика аккаунтов, 19.10) | каждые 15 мин (:07, :22, :37, :52) |
| `net notify summary` | 09:00 |
| `net cleanup --apply` | 04:30 через день |
| `net auth refresh` | 06:00 |

Сроки (`config['lead_minutes']`): карусель начинаем за 180 мин до слота, ролик — за 420 мин (голос ждёт ПК
владельца). Параллельно (`config['parallel']`): карусели 3, ролики 2 (у own-broll своя очередь на 2).

## 9. Общие правила кода

- Python 3.12, **только стандартная библиотека** (HTTP — `urllib.request`), как весь проект. Исключение —
  только если задача прямо разрешает.
- Стиль — как в соседнем коде проекта: модульный докстринг «зачем и что решил владелец», короткие комментарии по
  делу, английские комментарии, русские сообщения владельцу.
- Время хранится в UTC ISO (`common.iso()`), показывается владельцу по Москве (`common.msk()`).
- Секреты: только из `common.SECRETS` и `common.TELEGRAM_TOKEN`; никогда не печатать и не писать в журналы.
- Сетевые вызовы — только в рабочем коде; тесты без сети (подмена функций, фикстуры в `network/tests/fixtures/`).
- Тесты: `network/tests/test_<модуль>.py`, `unittest`, каждый в своей временной папке через переменные
  `NET_DATA`/`NET_SECRETS`/… (см. `network/tests/test_foundation.py`). Время — `common.set_now()`.
- Запись файлов — атомарно (`common.write_json`, `common.write_text`).

## 10. Решения после первого круга (12.10.2026, вечер)

Маршрут публикации через API в пунктах ниже — история; его заменяет решение владельца от 13.10 выше.
Параметры API сохранены для понимания старого кода, не для нового браузерного маршрута.

- **Instagram публикуем через «Facebook Login for Business»** (graph.facebook.com): только он официально даёт
  загрузку видео с нашего сервера (resumable `rupload.facebook.com`) и для рилс, и для видео-элементов карусели;
  публичного адреса у сервера нет. Instagram-аккаунт владельца привязывается к странице Facebook. Вариант
  «Instagram Login» остаётся в коде запасным (`api: "instagram"`), но пилот на `facebook`.
  Запись токена `auth.token('instagram', account)` для `api: "facebook"`:
  ```json
  {"api": "facebook", "api_version": "v25.0",
   "user_id": "<id профессионального Instagram-аккаунта (instagram_business_account)>", "username": "…",
   "page_id": "<id страницы Facebook>", "page_access_token": "<токен страницы>",
   "access_token": "<долгий токен пользователя Facebook или токен страницы — какой годен для публикации по документации>",
   "expires_at": "<UTC ISO или null, если токен бессрочный>", "scopes": ["…"], "issued_at": "…"}
  ```
  Отметка ИИ — `is_ai_generated=true` (поле API с 22.06.2026; у карусели — у родителя).
- **Окончательный отказ публикации** = `state='failed'` и `next_try_at IS NULL` (так пишет publisher); с
  `next_try_at` — ждёт повтора. Квитанция YouTube с `scheduled: true` (private + publishAt) — принятое расписание.
- **Концовка роликов** (владелец 12.10): остаётся «полный разбор — в Телеграме». В карточке аккаунта новое поле
  `telegram` (ссылка `https://t.me/…` или null): подписи рилс и описание Shorts ведут туда.
- **Бриф** (`topics.brief`) — не длиннее 2800 знаков: own-broll режет «пожелания» до 3000.
- Новые события: `limit_unavailable` (warn, monitors — показания лимита не читаются), `planner_error` (error,
  planner — карточка с неподдерживаемым часовым поясом).
- YouTube (документация обновлена Google 08.10.2026): `videos.insert` — отдельная корзина 100 вызовов в сутки, прочее —
  общие 10 000 единиц; непроверенный проект больше не обязательно оставляет ролики приватными — проверяем фактический
  `privacyStatus` ответа.
- Telegram: webhook бота снят (владелец: бот нигде не используется), chat_id владельца в
  `SECRETS/telegram.json`.

## 11. Доноры из ленты, очередь аккаунтов, варианты (владелец 23.10.2026)

- `config.json → donor_source: "feed"`: сеть берёт доноров из ленты доноров (`/opt/video-factory-scout/tools/feed.py`,
  база `FEED_DB` только на чтение) — там проверка картинки, допуск по смыслу, баллы из 14, копии. `net donors collect`
  и `screen` в этом режиме ничего не делают; `net donors pick` = `donor_feed.pick`. Ролики — take/maybe с 🟢/🟡
  картинкой, не русские; карусели — карусели Instagram ленты. score донора = итог ленты (+1 за 🟢). Норма дня —
  по одному донору на активный аккаунт с этим форматом в расписании (+ `daily.reserve`); непланированные выборы прошлых
  дней возвращаются в пул; карточка, пропущенная владельцем в боте, уходит из пула (`rejected`).
- Очередь: планировщик сдвигает порядок аккаунтов на дату (видео — ещё на один), лучший донор дня каждый день у
  другого аккаунта, лидеры карусели и ролика — у разных.
- Варианты: донор ленты с итогом ≥ `variant_min_total` (по умолчанию 11; владелец 23.10: «каждый донор идёт на 2 аккаунта» → в config.json 0, вариант у любого), уже взятый выпуском, при двух и более активных аккаунтах
  получает вторую строку `<id>#v2` (тот же url, `card.variant_of`). `registry.variant_blocked` отдаёт её только
  другому аккаунту и только на более поздний день; бриф (`topics.brief`) добавляет «## Вариант донора» — другой
  крючок, порядок и примеры, крючок первого варианта не повторять.
- Бот ленты: карточка, донора которой взяла сеть, получает «🤖 Взяла сеть: @ник · формат дата» и теряет кнопки;
  кнопка «В работу» на таком доноре заказ не запускает.
- Свои ссылки владельца (панель → «База доноров», `network/manual.py`): панель пишет `CONTROL/donors.json`
  (`{"donors": [{id, url, platform, kind, note, added_at}]}`, блокировка `CONTROL/.donors.lock`). `donor_feed.sync`
  заводит их донорами take со score 100+ (первыми, раньше — раньше добавленные), `card.source = "manual"`, без
  проверки, без ограничения возраста и языка; название и цифры читаются один раз (yt-dlp; Instagram — Apify
  instagram-scraper, у рилса ссылка на видео для `ig-donors`). Убранная из панели ссылка уходит из пула (`rejected`),
  если её ещё не взял выпуск. Свои ссылки считаются сильными — получают вариант для второго аккаунта.
- Неделя вперёд (владелец 23.10: «база на неделю сразу — я бы их отсматривал заодно и убирал лишнее»):
  `config.json → plan_days: 7` (по умолчанию 1 — прежний день) — `net donors pick` = `donor_feed.week`: `free_slots`
  (запланированный, но не начатый выпуск прошедшего дня → `skipped` «день прошёл, выпуск не начат», донор назад в пул;
  выпуск с донором, убранным владельцем из базы, → пустой слот, донор `rejected`; базовый донор, чей вариант уже взят,
  остаётся used), сегодняшние запасные назад в пул, `sync`, затем по дням окна: варианты (≥2 аккаунтов) →
  `donor_screen.pick` без запасных → `prepare` → `planner.plan`; пустой слот из-за пересечения тем — ещё одна попытка из
  пула; в конце запасные на сегодня из того, что неделя оставила. Работает и при остановленной сети (только план —
  producer ничего не запускает; события о нехватке молчат, `quiet`); при запущенной — одно `donor_week` (warn) на вид,
  если неделя не закрыта (сегодняшнюю нехватку сообщает planner). `topics.conflicts`: 14 дней — по всем живым выпускам
  аккаунта (planned/held тоже), не только published. Блокировка `state/donor-week.lock`.
- Чередование (владелец 24.10: «один день карусель, один день видео»): `config.json → alternate: true` (по умолчанию
  false) — `accounts.day_kinds(card, date)`: аккаунт с обоими форматами в `schedule` делает один в день, по очереди
  (`(дата.toordinal() + место карточки в accounts.json) % 2`: 0 — карусель, 1 — ролик), соседние аккаунты начинают с
  разного, сеть каждый день делает оба формата. Планировщик, норма дня (`donor_feed.active_quota(date=)`), покрытие
  недели и панель «Неделя» считают по нему; `free_slots` удаляет запланированный, но не начатый выпуск не того
  формата (`registry.drop_release`), донор — назад в пул. Новую карточку добавлять в конец — у остальных очередь не
  сдвинется.
  Лента: `feed.week_need` — по одному слоту в день на аккаунт.
- Пауза формата (владелец 29.10: «пока подписчиков нет — рилсы каждый день, карусели потом, на карусели инста не
  даёт показы»; «одобренные дни с каруселями оставь»): `config.json → paused: {"carousel": "2026-10-31"}` (по
  умолчанию `{}`) — `accounts.kinds(card, date)`: с этой даты формат не делается, второй формат аккаунта идёт
  каждый день (чередование до даты — как было); без даты (`active_quota()`) пауза считается действующей. Готовые и
  начатые выпуски до даты не трогаются — выходят по одобрению; `free_slots` с даты удаляет не начатые выпуски и пустые
  слоты (`skipped` без донора) паузного формата, донор — назад в пул. Снять паузу = убрать ключ.
- Один донор — один аккаунт (владелец 24.10: «донор не на 2 аккаунта, а на один»): `config.json → variants: false`
  (по умолчанию true) — `_variants` не заводит `#v2`, `donor_screen` не берёт уже заведённые; норма ленты
  (`feed.week_need`) = числу постов: 10 аккаунтов × 7 дней = 70 доноров в неделю при чередовании.
- Одобрение (владелец 26.10: «на выкладку только при условии, что я там одобрил… чтобы брак не опубликовался»):
  `config.json → require_approval: true` — publisher выкладывает `ready`-выпуск только если в `CONTROL/plan.json`
  `{approve: [{release, donor, at}]}` есть одобрение с ТЕМ ЖЕ донором (`content_plan.approved_at`); иначе ждёт, а в
  слот один раз шлёт `awaiting_approval` (warn → Телеграм). Одобрил после слота — выходит сразу, окно опоздания
  `late_publish_hours` считается от одобрения. Панель: POST `/api/network/plan/approve {release, donor, on}`
  (только `ready`/`held`; снять — on:false, пока не выкладывается). Замена после «Убрать» — новый донор, своё одобрение.
- Контент-план (владелец 24.10: «база что выкладывать», «вся неделя», «сам, если не убрал») —
  `network/content_plan.py`: `config.json → lead_minutes` = окну недели (10080), producer собирает посты сразу,
  ранние слоты первыми; publisher готовит подписи сразу, выкладка — в свой слот. Панель «Контент-план» (GET
  `/api/network/plan`, `plan_view.py`): дни × аккаунты, готовый ролик / слайды, подписи, слово, подарок. «Убрать»
  (POST `/api/network/plan/remove`) → `CONTROL/plan.json` `{remove: [{release, donor, at}]}` → `net-week.path` →
  `donor_feed.week` → `content_plan.apply` под `lock('tick')`: заказ `stop` + `trash` в своём режиме, донор
  `failed` (не `rejected` — его sync вернул бы из ленты), `reopen` — выпуск `skipped` + `SHORTAGE_ERROR`, свежий
  `order_slug net-<id>-r<N>`, строки publications
  (кроме вышедших) и media/prepared.json удаляются; неделя ставит следующего донора, producer собирает замену.
  Вышедший или выкладываемый не убирается (`plan_remove_refused`). Сбой заказа на будущий день без запасного →
  тот же `reopen` (донор `failed`, не больше `REFAIL_MAX` = 3 раз) + `kick` (`CONTROL/week-kick.json`).
- «Поменять местами» (владелец 27.10: «удерживаю карточку ролика донора и хочу, чтобы из него сделалась карусель на
  другом аккаунте… возможность менять местами»): в «Контент-плане» пост перетаскивают на другой → POST
  `/api/network/plan/swap {a, a_donor, b, b_donor}` (`b_donor: null` — пустой слот `skipped`) → `CONTROL/plan.json`
  `{swap: [{a, a_donor, b, b_donor, at}]}` → `net-week.path` → `content_plan.apply` (после «Убрать», тот же
  `lock('tick')`): слоты остаются своими (аккаунт, день, время, формат), меняются доноры; `donor.kind` = формату
  нового слота. Формат меняет только донор YouTube (`content_plan.fits`); карусель и рилс Instagram — только в свой
  формат. Начатый заказ — `stop` + `trash`, выпуск снова `planned` под свежим `order_slug`, publications и media
  удаляются; одобрение остаётся за донором и слотом, т. е. обоим нужно новое. На пустой слот донор переезжает, старый
  слот — `reopen` без порчи донора, неделя ставит туда следующего. Вышедший/выкладываемый, прошедший день или
  неподходящий формат — `plan_swap_refused`; поменявшийся пост — `stale`. Отметка применённого — kv
  `plan:swapped:<a>:<a_donor>:<b>:<b_donor>`.
- Панель «База доноров» → «Неделя»: GET `/api/network/donors/week` (`donors_view.week`: дни × аккаунты × формат, донор,
  сколько дней разложено и на сколько хватит базы); «Убрать» = `manual.hide` базового id (вариант уходит вместе с ним) —
  можно, пока выпуск только запланирован; `net-week.path` (PathChanged `control/donors.json`) → `net-week.service`
  (`net donors pick`) ставит следующего донора сразу.
- «Пропущено» → «Вернуть в очередь» (владелец 26.10: «возможность восстановить из пропущенных»): POST
  `/api/network/donors/restore` — удалённые возвращает `manual.restore`, как раньше, а карточки вкладки «Пропущено»
  (повтор темы `dup`, «Пропустить» в боте, правило картинки или языка, донор `failed`) — `manual.allow` →
  `CONTROL/donors.json → restored {id: время}` (метки старше 30 дней чистятся при записи, как `hidden`).
  `donor_feed.sync` читает такие карточки ленты в любом состоянии, кроме `taken`, без правила картинки и языка
  (`card.restored_at`, его же видит `donor_screen._eligible`); донора `failed` возвращает в пул один раз на метку — не
  получился снова, остаётся `failed`, пока владелец не вернёт ещё раз. Удаление (`hidden`) сильнее возврата. Донора,
  которого называет любой выпуск (`registry.donor_used`), панель вернуть не даёт.
- Проверка владельца (владелец 28.10: «оценка — прошёл он мою проверку или нет, и чтобы он использовался как донор
  только после моего одобрения»): `config.json → donor_approval: true` (по умолчанию нет — прежнее поведение). Донор
  ленты (`card.source = "feed"`, вариант — по базовому id) попадает в пул только из `CONTROL/donors.json → approved
  {id: время}` (`manual.approve` / `unapprove`, метки старше 60 дней чистятся при записи); остальные — `rejected`
  с note «ждёт проверки владельца» (`donor_feed.WAITING`), отметил позже — `sync` возвращает в `screened`. Свои ссылки
  владельца отметки не требуют. «Не прошёл» = `manual.hide` (снимает и отметку), `approve` возвращает убранного,
  «Вернуть в очередь» (`manual.allow`) тоже ставит отметку. `free_slots`: запланированный, но не начатый выпуск с
  неотмеченным донором → пустой слот (`freed.unapproved`), неделя ставит отмеченного. Панель: вкладка «На проверке»
  (статус `review`), «Прошёл» / «Не прошёл» / «Снять отметку», POST `/api/network/donors/approve {ids, on}`
  (снять нельзя, если выпуск уже начат); «Удалённые» переименованы в «Не прошли»; плитка недели — «Ждут твоей проверки: N».
- Лента раз в неделю (владелец 23.10 вечер: «раз в 7 дней собирается база… половину роликов берём у
  https://www.youtube.com/@RinatSuleyman, остальную половину ищем; можно вместо каруселей видео использовать, если
  карусели не найдутся»): feed.py — `EVERY_DAYS 7` (пятницы с 23.10), окна недели (IG 8 дней × 12, `MAX_AGE ig 9`,
  `KEEP_DAYS 7`, `SCREEN_CAP 60/30`, `YT_NEWEST 20`); шаг `trusted` после `screen`: шортсы канала из `TRUSTED` за неделю
  ранжируются по просмотрам, лайкам и комментариям против его медианы (с поправкой на возраст, длиннее 75 с — ×0,7),
  без роботов, взятого владельцем/сетью и тем поиска этой недели; лучшие на `share` недели сети (`week_need`: 7 × форматы
  аккаунтов, при ≥2 аккаунтах пополам) → items `state 'screened'`, `origin 'trusted'`, карточка `{verdict 'take', total
  13…8 по месту, points {}, trusted, rank, visual 'trusted'}`, обложка с i.ytimg.com; агентам и в бот не идут.
  Сеть: `donor_of` — у `card.trusted` нет правила картинки и языка (`card.trusted`, `rank` в карточке донора),
  `donor_screen._eligible` — язык любой. `donor_feed.videos_as_carousels`: пустой слот карусели недели после роликов —
  YouTube-донор-ролик, который неделя оставила (сначала русские, затем score) → `kind 'carousel'`, `picked` на дату,
  planner; `sync` больше не перезаписывает `kind` у известного донора. Панель: метка «@RinatSuleyman · №N за неделю»,
  «Карусель из ролика».
  Владелец 28.10: «перейти на донора Рината и сделать его основным» — config `trusted_share` (по умолчанию 0.5):
  доля роликов дня из `card.trusted`; `1` — все ролики дня от канала, поиск добирает только недостающее (сначала
  `only` не trusted, затем общий пул). В feed.py `TRUSTED share 1.0`; повтор темы у канала режется только по
  карточкам, которые владелец пропустил («skipped»), и не больше 3 шортсов одной темы за неделю — одну тему под
  разными углами сеть ставит на разные аккаунты (`topics.conflicts` — в пределах аккаунта).
