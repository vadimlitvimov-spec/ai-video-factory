# AI Video Factory («Цех»)

Из короткого текста цех собирает вертикальный ролик с озвучкой, титрами и анимацией или карусель для соцсетей. Первый результат можно получить на своём компьютере без API-ключей, видеокарты и регистрации в соцсетях.

## Передайте своему агенту

> Установи и открой мне https://github.com/vadimlitvimov-spec/ai-video-factory на этом компьютере. Прочитай AGENTS.md и SETUP.md, проверь запуск через vf-doctor. Оставь локальный режим, без платных вызовов и публикаций. Покажи, как собрать мой первый ролик.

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
2. Оставьте локальный голос, нажмите «Собрать ролик» и скачайте MP4 со звуком, 1080 × 1920.
3. Для слайдов откройте «Карусели», вставьте текст и нажмите «Собрать карусель». Скачайте ZIP с файлами PNG и MP4.

Заказы хранятся на вашем компьютере в томах Docker. Остановка через `docker compose stop` сохраняет их. Для нового запуска используйте ту же папку и `start.cmd` или `docker compose up -d --wait`.

## Что можно подключить

| Задача | Как это работает |
| --- | --- |
| Работа без ключей | Ваш сценарий до 1200 символов, синтетический голос eSpeak NG, анимированная графика и сборка FFmpeg. Если вместо текста дана открытая ссылка, цех попробует взять заголовок и описание. Он не расшифровывает звук исходника. |
| Сценарий по теме и озвучка | В [настройках](SETUP.md) укажите свою модель OpenAI, Gemini или Anthropic и при желании голос ElevenLabs. Выбор платных услуг делается при создании заказа. |
| Своя графика | [Две студии Remotion](docs/STUDIOS.md) для работы с агентом. Есть проверка кадров и подготовка стартовых ресурсов. |
| Свои каналы | [Инструкция для YouTube и Instagram](docs/CHANNELS.md). Карточка канала и авторизация в соцсети выполняются отдельно. Публикация требует явного запуска. |
| Автоматизация | [Архитектура](ARCHITECTURE.md) описывает исходные модули для отбора доноров, агентов, графики, проверки и публикации. Их разворачивают и настраивают отдельно. |

По умолчанию панель запускает локальную сборку. Для воспроизведения полного производственного процесса нужны собственные аккаунты, агентные инструменты, исходные материалы и службы. В репозитории нет подключений владельца, его рабочих баз, заказов и приватных библиотек. Автопилот и аренда GPU при установке выключены.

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
