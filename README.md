# AI Video Factory («Цех»)

Цех собирает короткие ролики и карусели из текста или по ссылке. В одной установке есть панель, сценарист, редактор, режиссёр, локальная озвучка, две студии Remotion и проверка готового MP4. Ключи нужны для внешних ИИ-сервисов. Первую сборку по своему тексту можно сделать без регистрации и видеокарты.

## Передайте своему агенту

> Установи и открой мне https://github.com/vadimlitvimov-spec/ai-video-factory на этом компьютере. Прочитай AGENTS.md и SETUP.md, проверь запуск через vf-doctor. Проверь, что доступны Kinetic и «Краб», покажи мастер подключения моих сервисов. Оставь расписание и публикации выключенными. Не используй платные сервисы без моего согласия.

## Запустите сами

**Windows.** Установите и откройте [Docker Desktop](https://www.docker.com/products/docker-desktop/) с Linux-контейнерами. [Скачайте ZIP](https://github.com/vadimlitvimov-spec/ai-video-factory/archive/refs/heads/main.zip), распакуйте его и дважды нажмите `start.cmd`. Дождитесь открытия панели в браузере. В первый раз интернет нужен для загрузки зависимостей.

**Linux и macOS.** Нужны Git, Docker и Docker Compose 2.24 или новее. Эти команды подойдут и для PowerShell в Windows.

```sh
git clone https://github.com/vadimlitvimov-spec/ai-video-factory.git
cd ai-video-factory
docker compose up -d --build --wait --wait-timeout 180
docker compose exec studio vf-doctor
docker compose exec studio vf-login
```

Откройте **всю одноразовую ссылку** из последней команды на том же компьютере. Для повторного входа снова выполните `docker compose exec studio vf-login`. Не пересылайте эту ссылку.

1. В форме «Новый ролик» нажмите «Вставить пример» или введите свой текст.
2. Оставьте «По этапам · с проверками» и локальный голос. В разделе «Графика» выберите Kinetic или «Краб», нажмите «Собрать ролик» и скачайте MP4 со звуком, 1080 × 1920.
3. Для слайдов откройте «Карусели», вставьте текст и нажмите «Собрать карусель». Скачайте ZIP с файлами PNG и MP4.

Заказы хранятся на вашем компьютере в томах Docker. Остановка через `docker compose stop` сохраняет их. Для нового запуска используйте ту же папку и `start.cmd` или `docker compose up -d --wait`.

## Что можно подключить

| Задача | Как это работает |
| --- | --- |
| Готовый текст | Введите до 1200 знаков. Программа сохранит формулировки, разобьёт текст на сцены и синхронизирует их с озвучкой. |
| Ссылка на источник | Можно взять открытое описание видео или распознать речь YouTube на CPU через Whisper. Модель загрузится при первом использовании. |
| ИИ и голос | Запустите [мастер подключения](docs/CONNECT.md) через `connect.cmd` в Windows или `python scripts/connect.py`. Выберите OpenAI, Gemini или Anthropic для сценариста, редактора и режиссёра. Для озвучки можно подключить свой голос ElevenLabs. |
| Графика | [Kinetic и «Краб»](docs/STUDIOS.md) устанавливаются автоматически. Есть быстрый вариант на FFmpeg и [инструкции для агента](AGENTS.md). |
| Расписание | Назначьте [время сборки](docs/SCHEDULE.md) одного ролика или карусели в форме заказа. Выполнение включается отдельно. |
| Публикация | [Подключите свой канал](docs/CHANNELS.md) через OAuth. Передача готового ролика в YouTube или Instagram требует отдельного подтверждения. |

В стандартном режиме все этапы работают на одном компьютере с Docker. Расписание выключено, файл остаётся на компьютере. Чтобы запускать заказы по времени, компьютер и цех должны быть включены. Внешние ИИ-сервисы могут списывать деньги по вашему тарифу.

В [архитектуре](ARCHITECTURE.md) описаны и дополнительные модули исходной системы. Автопоиск доноров, индивидуальные сцены с AI-аватаром, облачные GPU, аналитика сети и автопубликация требуют отдельной настройки. Приватные библиотеки, история заказов, аккаунты и секреты владельца в поставку не входят.

[Установка, обновление и устранение ошибок](SETUP.md) · [Инструкция для агента](AGENTS.md) · [Лицензия MIT](LICENSE)

## Как устроен цех

На иллюстрациях показана настроенная производственная система. При первой установке ваши заказы, подключения и статистика пусты.

![Карта процессов AI Video Factory](docs/assets/ceh-map.webp)

| Сборка ролика | Аналитика сети |
| --- | --- |
| ![Этапы сборки](docs/assets/ceh-pipeline.webp) | ![Аналитика сети](docs/assets/ceh-stats.webp) |
| ![Сценарий и звук](docs/assets/ceh-map-script.webp) | ![Графика и проверки](docs/assets/ceh-map-graphics.webp) |

## Навигация по коду

| Область | Файл | Что внутри |
| --- | --- | --- |
| Роли и проверка | [production_script.py](services/core/app/controlroom/production_script.py) и [production_qa.py](services/core/app/controlroom/production_qa.py) | План сцен, проверка текста, кадров и звука |
| Графические студии | [studio_render.py](services/core/app/controlroom/studio_render.py) | Озвучка, длительность сцен и рендер Remotion |
| Локальная сборка | [local_jobs.py](services/core/app/controlroom/local_jobs.py) | Состояние заказов и запуск рендера |
| Текст и сцены | [local_script.py](services/core/app/controlroom/local_script.py) | Источник, сценарист и сохранение результата |
| Видео и слайды | [local_render](services/core/app/controlroom/local_render) и [local_slides.py](services/core/app/controlroom/local_slides.py) | Ролик с голосом и архив карусели |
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

## Автор

Вадим Литвинов · [Лицензия MIT](LICENSE)
