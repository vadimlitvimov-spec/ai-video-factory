# AI Video Factory («Цех»)

**Автономный self-hosted конвейер генерации, проверки качества и публикации коротких вертикальных видео (Instagram Reels / YouTube Shorts) и каруселей.**

> *Self-hosted multi-agent AI video production platform: donor discovery → local MiniLM RAG → multi-agent scripting & motion graphics (Remotion / HyperFrames / HTML) → ElevenLabs speech synthesis → frame-exact FFmpeg compositing → automated QA & repair → official OAuth scheduling & retention analytics.*

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![TypeScript / React](https://img.shields.io/badge/React_%2B_TypeScript-Vite-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Control_Room-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL & SQLite](https://img.shields.io/badge/PostgreSQL_%2B_SQLite-Transactional_%2B_RAG-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![FFmpeg & Remotion](https://img.shields.io/badge/FFmpeg_%2B_Remotion-Frame--Exact_Render-007808)](https://ffmpeg.org/)
[![Docker Ready](https://img.shields.io/badge/Docker-Compose_Ready-2496ED?logo=docker&logoColor=white)](docker-compose.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

![Карта процессов AI Video Factory («Цех»)](docs/assets/ceh-map.webp)

> Интерактивная версия карты процессов доступна в [`docs/process-map.html`](docs/process-map.html) (откройте файл локально в браузере — можно масштабировать граф и кликать по каждому узлу).

---

## Быстрый старт (поставил и заработало)

В репозитории **нет чужих ключей, паролей, токенов и аккаунтов** — вы запускаете чистый инстанс и подключаете свои API-ключи и каналы. Полная пошаговая инструкция — в [`SETUP.md`](SETUP.md).

### Вариант 1: Docker Compose (Linux / macOS / Windows)

```bash
git clone https://github.com/vadimlitvimov-spec/ai-video-factory.git
cd ai-video-factory
cp .env.example .env
docker compose up -d --build

# Получить одноразовую ссылку входа в веб-панель Control Room (http://127.0.0.1:8879):
docker compose exec studio vf-login
```

### Вариант 2: Ubuntu / Debian / WSL2 одной командой

```bash
git clone https://github.com/vadimlitvimov-spec/ai-video-factory.git
cd ai-video-factory
sudo ./install.sh
./scripts/start.sh
```

`install.sh` сам ставит системные зависимости, настраивает PostgreSQL и все SQL-схемы, создаёт Python venv, собирает React-панель, генерирует стартовый набор SFX/музыки через FFmpeg и скачивает локальную ONNX-модель `MiniLM` для RAG. После запуска `./scripts/start.sh` сразу выдаст ссылку входа в панель `http://127.0.0.1:8879/#ticket=...`.

Проверить состояние всех сервисов и подключённых ключей:

```bash
./scripts/doctor.sh
```

---

## О проекте в цифрах

- **8 сервисов и воркеров** (запуск через Docker Compose, `./scripts/start.sh` или `systemd`) + веб-панель оператора на React 19 / TypeScript (`services/core/panel-src`).
- **Полный набор агентных контрактов и 12 скилов** (`audio-to-broll`, `kinetic-cutout-reels`, `general-video`, `hyperframes*`) + Remotion/HTML шаблоны.
- **13-этапный детерминированный пайплайн** сборки ролика с транзакционным лизингом задач (`PostgreSQL FOR UPDATE`) и идемпотентной защитой от повторных платных вызовов внешних API (`provider_calls`).
- **2 локальных RAG-контура** (сценарист и агент графики) на квантованной `paraphrase-multilingual-MiniLM-L12-v2` (ONNX) + `SQLite` — поиск до 2 релевантных примеров с учётом реального удержания зрителей.
- **Аналитика удержания и честный ML-эксперимент:** собрано 243 кривых удержания Reels с привязкой к таймкодам монтажа; проведён эксперимент с `CatBoost` для прогноза доли пролистываний первых 3 секунд (обучение на 199 роликах, временная валидация на 147 более поздних) — простое среднее по аккаунту дало меньшую ошибку, поэтому модель осознанно оставлена вне продакшена.
- **Автоматические QA-гейты и самовосстановление:** проверка `0` пустых кадров, контроль стыков и безопасных зон, детекция артефактов и автоматический ремонт заказов (`order_repair.py`).
- **GPU Compute Offload + ComfyUI Studio:** вынос тяжёлых рендеров и генерации изображений на арендованные GPU (RunPod) с жёсткими лимитами бюджета, watchdog и валидацией результата через `ffprobe`.
- **Подтверждённый масштаб эксплуатации:** более **3,7 млн просмотров** и **260 тыс.+ взаимодействий** по сети каналов, управляемой из единой панели.

---

## Интерфейс оператора и пайплайн

| 13-этапный конвейер сборки ролика и QA | Сводная аналитика по сети каналов |
| :---: | :---: |
| ![Пайплайн сборки](docs/assets/ceh-pipeline.webp) | ![Аналитика сети](docs/assets/ceh-stats.webp) |

| Сценарий, RAG и озвучка | Графика (Remotion / HTML) и QA-цикл |
| :---: | :---: |
| ![Сценарий и звук](docs/assets/ceh-map-script.webp) | ![Графика и проверки](docs/assets/ceh-map-graphics.webp) |

---

## Архитектура монорепозитория

Подробный разбор архитектуры, транзакций и схем БД — в [`ARCHITECTURE.md`](ARCHITECTURE.md).  
Инструкция по установке и подключению своих ключей — в [`SETUP.md`](SETUP.md).

```text
ai-video-factory/
├── install.sh                           # Установщик одной командой для Ubuntu / Debian / WSL2
├── Dockerfile                           # Контейнерный образ со всеми сервисами и собранным UI
├── docker-compose.yml                   # Стек PostgreSQL 16 + Studio UI + API + Image Studio
├── requirements.txt                     # Базовые Python-зависимости всех сервисов + RAG
├── requirements-ml.txt                  # Опциональный локальный ML-стек (WhisperX / torch / OpenCV)
├── scripts/
│   ├── start.sh / stop.sh               # Запуск и остановка сервисов без systemd
│   ├── login-link.sh                    # Генерация одноразовой ссылки входа в веб-панель
│   ├── doctor.sh                        # Самодиагностика окружения, БД, RAG и API-ключей
│   ├── init-db.py                       # Идемпотентная инициализация всех 5 SQL-схем PostgreSQL
│   ├── download-rag-model.sh            # Загрузка локальной MiniLM ONNX модели с SHA-256 проверкой
│   ├── generate-demo-audio.py           # Генерация роялти-фри стартовых SFX и музыки через FFmpeg
│   └── install-systemd.sh               # Опциональная установка 24/7 systemd-юнитов на VPS
├── docs/
│   ├── process-map.html                 # Интерактивная карта всех процессов (n8n-вид)
│   └── assets/                          # Анонимизированные скриншоты панели и схем пайплайна
├── services/
│   ├── core/                            # Ядро оркестрации, FastAPI Control Room, PostgreSQL, React UI
│   │   ├── app/factory/                 # Граф пайплайна, FFmpeg-композитинг, маттинг, QA, ремонт, store
│   │   ├── app/controlroom/             # REST API панели, тикет-сессии + CSRF, модули доменов
│   │   ├── app/personal_studio/         # RunPod/ComfyUI генератор с SSRF-валидацией и workflow-графами
│   │   ├── app/learning/                # Движок накопления правил по обратной связи
│   │   ├── panel-src/                   # React 19 + TypeScript + Vite + Tailwind/shadcn панель оператора
│   │   ├── infra/                       # SQL-схемы PostgreSQL и systemd-юниты
│   │   └── tests/                       # Автотесты контроля, выравнивания, рендер-часов и качества кадров
│   ├── broll-engine/                    # Многоагентный движок B-roll, RAG, Remotion и HyperFrames-графики
│   │   ├── tools/                       # writer_rag.py, graphics_rag.py, instagram_curves.py, obr.py, lite.py, QA, раннеры агентов
│   │   ├── agent*/                      # Полные системные контракты агентов (agent, agent-lite, agent-script, agent-repair)
│   │   ├── skills/                      # Все 12 скилов (audio-to-broll, kinetic-cutout-reels, general-video, hyperframes*)
│   │   ├── assets/                      # CSS/JS-система сцен, камер, переходов и метаданные SFX/музыки
│   │   ├── config/                      # Рабочие шаблоны конфигурации (*.example.json)
│   │   └── tests/                       # Тесты RAG и логики удержания
│   ├── network-orchestrator/            # Автономный планировщик и публикатор 24/7 (Instagram / YouTube / TG)
│   │   ├── network/                     # Планировщик слотов, OAuth 2.0, адаптеры платформ, автоответы, метрики, x_search
│   │   ├── network/tests/               # Изолированный набор unit & dry-run тестов с offline-фейками
│   │   └── deploy/                      # systemd services + timers (tick, plan, donors, stats, cleanup)
│   ├── carousel-studio/                 # Конвейер генерации анимированных и статических каруселей
│   ├── image-studio/                    # FastAPI-студия генерации изображений на RunPod + ComfyUI + pytest
│   ├── gpu-compute-offload/             # Мост безопасного выноса тяжёлых FFmpeg/рендер-задач на GPU
│   ├── donor-scout/                     # Сбор, визуальный скрининг и ранжирование видео-доноров
│   └── gift-agent/                      # Агент подбора и валидации лид-магнитов (ссылок и кодовых слов)
├── .env.example                         # Полный список переменных окружения без секретов
├── SETUP.md                             # Подробная инструкция установки и подключения своих ключей
└── ARCHITECTURE.md                      # Архитектурный разбор системы
```

---

## Навигация по коду (что посмотреть в первую очередь)

| Область | Файл | Что внутри |
| :--- | :--- | :--- |
| **RAG сценариста** | [`services/broll-engine/tools/writer_rag.py`](services/broll-engine/tools/writer_rag.py) | Локальные эмбеддинги MiniLM (ONNX), SQLite-индекс, отбор до 2 примеров по 24h `skip_rate` и `reach` |
| **RAG графики и кривые удержания** | [`services/broll-engine/tools/graphics_rag.py`](services/broll-engine/tools/graphics_rag.py) | Анализ 100-точечных кривых удержания YouTube + связка со сценами и визуальными тегами |
| **Метрики Reels по таймкодам** | [`services/broll-engine/tools/instagram_curves.py`](services/broll-engine/tools/instagram_curves.py) | Ингест и SQLite-аналитика удержания Reels с привязкой к монтажным интервалам |
| **Покадровый FFmpeg-композитинг** | [`services/core/app/factory/media_pipeline.py`](services/core/app/factory/media_pipeline.py) | Точный расчёт фреймрейта, склейка сцен, нормализация, маттинг и контроль дефектов |
| **Идемпотентный биллинг API** | [`services/core/app/factory/providers.py`](services/core/app/factory/providers.py) | Транзакционная постановка задач (`FOR UPDATE` + `input_hash`) без дублей платных вызовов |
| **GPU Offload и валидация рендера** | [`services/gpu-compute-offload/compute_offload.py`](services/gpu-compute-offload/compute_offload.py) | Безопасная песочница путей, вынос рендера и строгая проверка результата через `ffprobe` |
| **RunPod / ComfyUI оркестратор** | [`services/image-studio/app/runpod.py`](services/image-studio/app/runpod.py) | Управление GPU-подами с жёсткими лимитами стоимости (`GPU_HOURLY_LIMIT`, `GPU_COMPUTE_BUDGET`) |
| **Планировщик сети и ротация доноров** | [`services/network-orchestrator/network/planner.py`](services/network-orchestrator/network/planner.py) | Детерминированное планирование слотов по аккаунтам с откатом при сбоях и резервом доноров |
| **Официальный OAuth 2.0 + CSRF** | [`services/network-orchestrator/network/auth.py`](services/network-orchestrator/network/auth.py) | Подключение и автообновление токенов Instagram Business API и YouTube Data API |
| **Веб-панель оператора (React + TS)** | [`services/core/panel-src/src/App.tsx`](services/core/panel-src/src/App.tsx) | Интерфейс управления заказами, контент-планом, донорами, статистикой и ресурсами |
| **SQL-схемы PostgreSQL** | [`services/core/infra/production.sql`](services/core/infra/production.sql) | Таблицы задач, лизинга воркеров, артефактов и учёта вызовов провайдеров |

---

## Безопасность

- Все `.env`, API-ключи, OAuth-токены, cookie-файлы, прокси-конфиги, базы данных, реальные IP-адреса и аккаунты полностью исключены из репозитория.
- `NET_DRY_RUN=1` и `GPU_SPENDING_ENABLED=false` включены по умолчанию, чтобы случайный запуск никогда не списал деньги и ничего не опубликовал без вашего явного подтверждения.
- Вход в веб-панель защищён одноразовыми SHA-256 тикетами (`vf-login`), HttpOnly-куками и проверкой `Origin` + `X-CSRF-Token`.

---

## Автор

**Вадим Литвинов** — AI Engineer / Vibe Coder & AI Automation Systems  
Разработка production AI-систем, многоагентных пайплайнов, RAG, веб-сервисов и автоматизации медиапродакшена.
