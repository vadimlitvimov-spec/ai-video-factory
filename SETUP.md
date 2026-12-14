# Установка и запуск AI Video Factory («Цех»)

Подробное руководство, как поднять «Цех» с нуля на чистой машине и подключить свои ключи, голоса, аватары и каналы. Никаких чужих логинов, паролей, токенов и аккаунтов в репозитории нет — вы подключаете только свои.

---

## Вариант 1. Запуск через Docker Compose (быстрее всего)

Подходит для Linux, macOS и Windows (Docker Desktop / WSL2).

```bash
git clone https://github.com/vadimlitvimov-spec/ai-video-factory.git
cd ai-video-factory
cp .env.example .env
# По желанию сразу пропишите в .env пароль POSTGRES_PASSWORD и свои API-ключи
docker compose up -d --build
```

Через 1–2 минуты (пока соберётся React-панель, применятся миграции PostgreSQL и скачается локальная ONNX-модель RAG) получите одноразовую ссылку для входа в веб-панель:

```bash
docker compose exec studio vf-login
```

Откройте выданную ссылку `http://127.0.0.1:8879/#ticket=...&next=#/own-broll` в браузере — панель обменяет одноразовый тикет на защищённую HttpOnly-сессию на 30 дней.

Проверить состояние всех компонентов внутри контейнера:

```bash
docker compose exec studio vf-doctor
```

Остановить стек:

```bash
docker compose down
```

> По умолчанию порты `8879`, `8877`, `8765`, `8895` привязаны строго к `127.0.0.1`, чтобы операторская панель не торчала в открытый интернет. На удалённом VPS подключайтесь через SSH-туннель (`ssh -L 8879:127.0.0.1:8879 user@your-vps`) или обратный прокси с HTTPS и авторизацией (добавив домен в `FACTORY_ALLOWED_HOSTS` в `.env`).

---

## Вариант 2. Установка на Ubuntu / Debian / WSL2 (`install.sh`)

```bash
git clone https://github.com/vadimlitvimov-spec/ai-video-factory.git
cd ai-video-factory
sudo ./install.sh
```

Что сделает `install.sh` автоматически:
1. Поставит системные пакеты (`postgresql`, `ffmpeg`, `nodejs 22`, `python3`, `git`, `curl`).
2. Создаст симлинки `/opt/video-factory*` → `services/*` и CLI-команды `own-broll`, `carousel`, `net`, `vf-login`, `vf-doctor`.
3. Создаст рабочие каталоги в `/srv/video-factory` и `/var/lib/video-factory`.
4. Сгенерирует чистый `.env` со случайным паролем PostgreSQL и скопирует стартовые конфиги (`engine.json`, `presenters.json`, `kinetic-accounts.json`, `agent-script-by-account.json`, `carousel-studio/engine.json`).
5. Создаст виртуальное окружение `/opt/video-factory/venv`, поставит все зависимости из `requirements.txt` и браузер Playwright Chromium.
6. Создаст роль и базу PostgreSQL `video_factory` и накатит все SQL-схемы (`production.sql`, `controlroom.sql`, `learning.sql`, `voice-bridge.sql`, `probe.sql`).
7. Соберёт веб-панель оператора на React 19 + TypeScript (`services/core/panel-src` → `web-next`).
8. Инициализирует пустой реестр сети публикаций (`net accounts init-pilot`).
9. Сгенерирует стартовый роялти-фри набор SFX/музыки через FFmpeg (`scripts/generate-demo-audio.py`) и скачает локальную ONNX-модель `paraphrase-multilingual-MiniLM-L12-v2` для RAG (`scripts/download-rag-model.sh`).

### Полезные флаги `install.sh`
- `--skip-apt` — пропустить `apt-get` (если системные пакеты уже установлены).
- `--with-ml` — дополнительно установить локальный ML-стек (`requirements-ml.txt`: `faster-whisper`, `whisperx`, `torch`, `opencv`).
- `--skip-rag` — не скачивать ONNX-модель RAG сейчас (можно докачать позже через `./scripts/download-rag-model.sh`).
- `--skip-playwright` — пропустить скачивание Chromium для Playwright.

### Запуск и вход в панель

```bash
./scripts/start.sh
```

Скрипт поднимет веб-панель (`:8879`), Control Plane API (`:8877`), Health (`:8765`), Image Studio (`:8895`) и сразу выведет одноразовую ссылку входа `http://127.0.0.1:8879/#ticket=...`.

- Получить новую ссылку входа в любой момент: `./scripts/login-link.sh` (или `vf-login`).
- Проверить диагностику: `./scripts/doctor.sh` (или `vf-doctor`).
- Остановить все фоновые процессы: `./scripts/stop.sh`.
- Для 24/7 работы на Ubuntu VPS через `systemd`:

```bash
sudo ./scripts/install-systemd.sh
```

---

## Подключение своих ключей и аккаунтов

### 1. API-ключи (`.env`)
Откройте `.env` и заполните только те провайдеры, которыми планируете пользоваться:
- **LLM:** `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`.
- **Озвучка:** `ELEVENLABS_API_KEY`, `ELEVENLABS_DEFAULT_VOICE_ID`.
- **AI-аватары (если используете HeyGen):** `HEYGEN_API_KEY`.
- **Генерация изображений на GPU (RunPod + ComfyUI):** `RUNPOD_API_KEY`, `RUNPOD_VOLUME_ID`, `RUNPOD_IMAGE`, затем переключите `GPU_SPENDING_ENABLED=true` и задайте безопасные лимиты `GPU_HOURLY_LIMIT` / `GPU_COMPUTE_BUDGET`.

### 2. CLI-агенты для сборки B-roll (`broll-engine`)
Многоагентный движок графики и сценариев умеет работать через CLI-агентов (`agy` / `claude` / `codex`):
- Авторизуйте свой аккаунт через утилиты в `services/broll-engine/bin/` (`agy-login`, `claude-login`) или `codex login`.
- Укажите свои локальные профили в `services/broll-engine/engine.json` (секция `claude.accounts` / `pool_accounts` / `agy` / `codex`) и `services/carousel-studio/engine.json`.
- Чтобы включить фоновый воркер и диспетчер заказов B-roll при запуске через `start.sh` или Docker, задайте в `.env`:
  ```env
  VF_START_WORKER=1
  VF_START_DISPATCH=1
  ```

### 3. Ведущие, голоса и стили графики
- Отредактируйте `services/broll-engine/presenters.json` — пропишите ID ваших голосов ElevenLabs и (при необходимости) ID ведущих/аватаров.
- Отредактируйте `services/broll-engine/kinetic-accounts.json` — перечислите ID аккаунтов, для которых используется кинетическая графика Remotion.

### 4. Соцсети (Instagram Reels, YouTube Shorts, Telegram)
- Пока `NET_DRY_RUN=1` в `.env`, сеть работает в безопасном оффлайн-режиме симуляции и ничего никуда не публикует.
- Чтобы подключить реальные каналы:
  1. Пропишите `INSTAGRAM_CLIENT_ID` / `INSTAGRAM_CLIENT_SECRET` (Meta App) и `YOUTUBE_CLIENT_ID` / `YOUTUBE_CLIENT_SECRET` (Google Cloud OAuth) в `.env`.
  2. Положите токен своего Telegram-бота в файл `/var/lib/video-factory/telegram-bot.token` (`chmod 600`) и укажите `NET_TG_CHANNEL_ID` в `.env`.
  3. Добавьте карточки своих аккаунтов в веб-панели («Сеть аккаунтов») или через CLI `net accounts ...`, пройдите OAuth-подключение и переведите `NET_DRY_RUN=0`.

### 5. Своя музыка и звуковые эффекты (SFX)
По умолчанию `scripts/generate-demo-audio.py` создаёт синтезированные роялти-фри стартовые файлы SFX и фоновой музыки, чтобы рендер работал сразу. Чтобы поставить свою музыку или звуки:
1. Положите свои `.mp3`/`.wav` в `services/broll-engine/assets/music/` и `services/broll-engine/assets/sfx/`.
2. Синхронизируйте контрольные суммы:
   ```bash
   python3 scripts/generate-demo-audio.py --sync-hashes
   ```

---

## Проверка тестами (без внешних API-ключей)

```bash
# 1. Полный набор unit & dry-run тестов network-orchestrator (stdlib only)
cd services/network-orchestrator
NET_DRY_RUN=1 python3 -m unittest discover -s network/tests -p "test_*.py"

# 2. Тесты студии генерации изображений (pytest)
cd ../image-studio
/opt/video-factory/venv/bin/pytest tests/

# 3. Тесты локального RAG и анализа удержания (broll-engine)
cd ../broll-engine
/opt/video-factory/venv/bin/pytest tests/
```
