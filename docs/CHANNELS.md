# Как подключить собственные каналы

Для локального MP4 каналы не нужны. Шаги 1–4 только привязывают аккаунты. На шаге 5 можно отдельно отправить готовый ролик. Оставьте `NET_DRY_RUN=1` в `.env`. Сеть для обмена кодом OAuth и отправки разрешайте только на время конкретной команды.

Запускайте команды Docker из папки проекта. Для установки через `install.sh` замените `docker compose exec studio vf-net` на `vf-net`, а `docker compose exec -e NET_DRY_RUN=0 studio vf-net` на `NET_DRY_RUN=0 vf-net`. Используйте того же пользователя Linux, который запускает панель, без `sudo`.

## 1. Создайте карточку

Выберите ID от 2 до 32 символов из строчных латинских букв, цифр и дефиса. Укажите свой ник. Используйте тот же ID на всех шагах. В примерах это `studio`.

```bash
docker compose exec studio vf-net accounts upsert studio --nick my_studio --title "Мой канал"
docker compose exec studio vf-net accounts validate
```

Повторная команда обновит только переданные поля. Дополнительно можно указать `--bio`, `--telegram https://t.me/my_studio`, `--voice-id`, `--look-id`, `--video-time 18:00` или `--carousel-time 12:00`. Время московское. У новой карточки нет расписания и подключённых площадок. Стартовая карточка `miss` демонстрационная, обе площадки в ней отключены.

## 2. Заполните только нужные настройки

Владелец вводит секреты лично в локальный `.env`. Не передавайте пароли, токены, одноразовые коды или адрес после входа в чат, историю команд и Git. У существующей установки приватные файлы `google-client.json` и `instagram-app.json` в `NET_SECRETS` имеют приоритет для своих платформ.

| Площадка | Что заполнить |
| --- | --- |
| YouTube | В проекте Google для YouTube Data API и YouTube Analytics API создайте клиент OAuth типа Desktop. Укажите `YOUTUBE_CLIENT_ID` и `YOUTUBE_CLIENT_SECRET`. По умолчанию `YOUTUBE_REDIRECT_URI=http://127.0.0.1:49197/`. |
| Instagram | Для загрузки локальных видео используйте Facebook Login и профессиональный аккаунт Instagram, связанный со страницей Facebook. Укажите `INSTAGRAM_CLIENT_ID`, `INSTAGRAM_CLIENT_SECRET` и `INSTAGRAM_REDIRECT_URI`. Нужен точный HTTPS-адрес обратного перехода из настроек вашего приложения, без параметров запроса. |
| Telegram | Назначьте своего бота администратором канала с правом размещать записи. В `NET_TG_CHANNEL_ID` укажите числовой ID канала вида `-100…` или `@username`. `NET_TELEGRAM_TOKEN` содержит путь к локальному файлу. |

После изменения `.env` обновите окружение запущенного контейнера. Выполняйте это между заказами.

```bash
docker compose up -d studio
```

В Linux `vf-net` читает `.env` при каждом вызове.

## 3. Авторизуйтесь

Откройте ссылку из поля `url` в своём браузере. Войдите в нужный канал и подтвердите разрешения. Если после согласия браузер не смог открыть локальный адрес, скопируйте его целиком из адресной строки вместе с `code` и `state`. Вставьте в скрытое поле команды с `--prompt` в своём терминале. На это есть 30 минут. Новая ссылка отменяет предыдущую. Перед `accounts link` сравните имя и ID из ответа с выбранным каналом.

### YouTube

```bash
docker compose exec studio vf-net auth youtube-url studio
docker compose exec -e NET_DRY_RUN=0 studio vf-net auth youtube-code studio --prompt
docker compose exec studio vf-net accounts link studio youtube
```

### Instagram

```bash
docker compose exec studio vf-net auth instagram-url studio --api facebook
docker compose exec -e NET_DRY_RUN=0 studio vf-net auth instagram-code studio --prompt
docker compose exec studio vf-net accounts link studio instagram
```

Если программа предложила несколько страниц, повторите вторую команду с тем же адресом и `--page ID` в конце. Затем выполните привязку.

При использовании Instagram Login вместо Facebook Login укажите данные этого приложения и `--api instagram`. В этом режиме программа передаёт Meta ссылку на видео. Для него и слайдов-картинок нужен публичный HTTPS-доступ к подготовленным медиа по `instagram_public_media_base_url` в `/srv/video-factory/network/config.json`. Выдавайте доступ только к файлам публикации. Не открывайте панель, файлы настроек или весь каталог данных в интернет.

### Telegram

```bash
docker compose exec studio vf-net auth telegram-token --prompt
docker compose exec studio vf-net channel status
```

Введите токен бота в скрытое поле в терминале. Команда сохраняет его локально с правами `0600`. Для сознательной замены добавьте `--replace`. Канал Telegram общий для редакции. Поле `--telegram` в карточке служит лишь ссылкой для подписей. При наличии старого блока `channel` в `config.json` его настройки имеют приоритет.

## 4. Проверьте привязки

```bash
docker compose exec studio vf-net accounts show studio
docker compose exec studio vf-net auth status
```

У привязанных Instagram и YouTube будет `enabled: true`, а в статусе OAuth — `exists: true`. Статус показывает локально сохранённые данные. Он не проверяет публикацию и действительность прав в интернете. Для другого канала той же площадки создайте новую карточку. Не удаляйте том `vf_var` с сохранёнными доступами.

## 5. Отправьте один готовый ролик вручную

Сначала посмотрите готовый ролик в панели. Найдите его полный идентификатор `slug` в списке. Подставьте его вместо `local-UUID`, укажите свою карточку, заголовок и при необходимости описание.

```bash
docker compose exec studio vf-net publish-local list
docker compose exec studio vf-net publish-local local-UUID studio youtube --title "Название" --description "Описание"
```

Эта проверка полностью локальная. Команда берёт `jobs/local-UUID/delivery/final.mp4`, проверяет состояние заказа и сверяет SHA-256 с `delivery/review.json`. Проверьте в ответе `state: preview`, `linked: true`, нужные `account` и `target`. Если уже стоит `published`, посмотрите ссылку `permalink`. При `linked: false` вернитесь к привязке.

**Следующая команда запросит реальную публичную публикацию.** Запускайте её только с явного согласия владельца на этот ролик и канал. Оставьте постоянную настройку `.env` без изменений. Для YouTube используется режим Shorts с отметками о синтетическом контенте и о том, что видео не предназначено для детей. Пользуйтесь командой только если это соответствует ролику.

```bash
docker compose exec -e NET_DRY_RUN=0 studio vf-net publish-local local-UUID studio youtube --title "Название" --description "Описание" --confirm
```

Для Reels замените `youtube` на `instagram` и на проверке, и при отправке. Нужен **Facebook Login**. Заголовок и описание станут подписью под роликом. Службы, расписание и автопилот запускать не требуется.

При отправке команда проверяет доступ к выбранному каналу. Если карточка указана при создании ролика, сменить её нельзя. Иначе карточка закрепляется перед первой загрузкой. Один заказ можно отправить по одному разу на каждую площадку этой карточки. Повтор возвращает прежний результат с `reused: true`. Если связь оборвалась и исход отправки неизвестен, команда блокирует повтор. Проверьте канал вручную. Журнал попыток находится в `NET_DATA/registry.sqlite` на томе `vf_srv`. Сохраните этот том вместе с `vf_var` при обновлении.
