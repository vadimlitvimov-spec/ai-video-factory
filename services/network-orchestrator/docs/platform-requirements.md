# Требования площадок для конвейера

Обновлено 12.10.2026 по [CONTRACTS §1 и §10](../network/CONTRACTS.md): один аккаунт, карусель в 12:00 и ролик в 18:00 по Москве; YouTube — только Shorts; ролик публикуем из выдачи ×1.15. Instagram — Facebook Login for Business с привязанной страницей Facebook; Telegram уже подключён. Это настройки проекта.

## Instagram: доступ и форматы

Для пилота выбран **Instagram API with Facebook Login for Business**, `graph.facebook.com/v25.0`: профессиональный аккаунт Business / Creator обязательно связан со страницей Facebook; Facebook-профиль владельца управляет этой страницей. Приложение типа Business содержит Facebook Login for Business, Instagram → API setup with Facebook login и Messenger / Instagram Messaging для сообщений. Свой бизнес работает со Standard Access без App Review, в Development с ролями приложения; для чужих бизнесов нужен Advanced Access / App Review и применимые проверки бизнеса. ([Подключение][ig-api], [Вход][ig-login], [App Review][ig-review], [Messaging][ig-messaging])

**Сверить с auth после fix-meta-auth:** базовые права по документации — `instagram_basic`, `instagram_content_publish`, `instagram_manage_comments`, `instagram_manage_insights`, `instagram_manage_messages`, `pages_show_list`, `pages_read_engagement`, `pages_manage_metadata`. При ролях через Business Manager публикации/Insights указывают дополнительные `ads_management` / `ads_read`; обзор Messaging также перечисляет `business_management` — применимость проверяет auth. Текущая копия auth ещё использует Instagram Login. ([Facebook Login][ig-login], [Publishing][ig-publish], [Insights][ig-insights], [Messaging][ig-messaging]) На странице App Review встречается вариант `...content_publishing`; для OAuth используем `...content_publish` из документации входа и публикации.

В Development данные и тестовые публикации видны людям с ролями приложения; для публичного запуска отдельно проверить Live и требования кабинета. Standard Access для Messaging также ограничивает тестовые диалоги участниками приложения. ([Режимы][ig-modes], [Messaging overview][ig-messaging-overview])

| Материал | Подтверждённые требования API | Наш профиль подготовки |
|---|---|---|
| Карусель | До 10 изображений/видео; отдельные контейнеры детей, затем `media_type=CAROUSEL` с `children`; у видео-ребёнка `media_type=VIDEO`, `is_carousel_item=true`; Reels в карусель не включаются | Слайды MP4 по 12 с, 1080×1350 (4:5), единый размер; максимум 10 слайдов |
| Изображение | JPEG, до 8 MB, пропорции от 4:5 до 1.91:1, ширина 320–1440, sRGB | Если нужны фото — JPEG 1080×1350; PNG не отправляем как `image_url` |
| Reels | MOV/MP4, H.264 или HEVC, progressive, closed GOP, 4:2:0; 23–60 fps; ширина до 1920; 3 с–15 мин; до 300 MB; VBR до 25 Mbps; рекомендовано 9:16 | MP4/H.264, 1080×1920, 30 fps, примерно 30–75 с до ускорения; проверяем итоговый файл |
| Звук Reels | AAC, частота до 48 kHz, 1–2 канала, 128 kbps | AAC 48 kHz, 128 kbps |
| Обложка Reels | JPEG до 8 MB, рекомендовано 9:16; `cover_url` имеет приоритет над `thumb_offset` | JPEG 1080×1920 либо кадр ролика по `thumb_offset` |
| Подпись | До 2200 символов, 30 хэштегов, 20 упоминаний; подпись карусели задаётся у родителя | Проверять до отправки |

Источники таблицы: [Content Publishing][ig-publish], [IG User Media: форматы, поля и ограничения][ig-media]. У MP4/MOV не должно быть edit lists; `moov` должен находиться в начале файла. Поддержка формата не гарантирует показ в рекомендациях.

**Видео-элементы карусели:** текущая полученная страница не содержит отдельной полной таблицы их длительности, размера и обязательности аудиодорожки. Не выдаём распространённые числа «3–60 с / 100 MB» за заново подтверждённые требования 2026 года и не переносим на них пределы Reels. Наши 12 с и 4:5 — заданный рабочий профиль; приёмка бесшумных MP4 должна подтвердить его на тестовом аккаунте. Если площадка требует звук, media-prep добавляет техническую тихую AAC-дорожку; потребность нужно проверить, а не предполагать. ([Параметры видео-детей][ig-media], [Карусель][ig-publish])

### Загрузка и лимиты

- **Пилот загружает локальные видео напрямую:** создание контейнера с `upload_type=resumable` через `graph.facebook.com`, затем передача файла в `rupload.facebook.com`; это доступно для Facebook Login for Business, включая Reels и видео-детей карусели. Публичный медиахостинг для этих видео не нужен. ([Content Publishing][ig-publish], [Resumable][ig-resumable])
- Для `cover_url` по-прежнему нужен публичный JPEG; без хостинга адаптер выбирает кадр Reels через `thumb_offset`. Запасной `api: "instagram"` потребует отдельно настроенного публичного медиахостинга; пилот сохраняет токен с `api: "facebook"`, `user_id` связанного Instagram, `page_id` и `page_access_token`. ([Media reference][ig-media], [CONTRACTS §10](../network/CONTRACTS.md#10-решения-после-первого-круга-12102026-вечер))
- Главный раздел Rate Limit указывает **100 API-публикаций за скользящие 24 часа**, карусель считается одной; в подразделе Carousel осталось **50**. До согласования проверяющим используем консервативный потолок 50 и реальное значение `content_publishing_limit`; пилот делает только 2 публикации в сутки. Это явно зафиксированная неоднозначность документации, а не два независимых лимита. ([Оба числа на одной странице][ig-publish])
- На аккаунт — до **400 создаваемых контейнеров за скользящие 24 часа**, контейнер живёт **24 часа**; повторные попытки тоже нужно учитывать. Карусель из 7 слайдов создаёт 8 контейнеров, а с Reels получается 9 контейнеров в сутки без повторов — наш расчёт. ([Контейнеры][ig-media])
- После загрузки ждать `status_code=FINISHED`, затем публиковать; получение ID контейнера ещё не означает успешную обработку или публикацию. ([Статусы][ig-publish])

## YouTube: Shorts и квоты

| Что | Требование / рабочее решение | Источник |
|---|---|---|
| Shorts | Для новых загрузок — квадратное или вертикальное видео, до 3 минут; наш профиль 1080×1920. `#Shorts` не является условием в перечне критериев | [Справка Shorts][yt-shorts] |
| Кодирование | Рекомендуются MP4, H.264, progressive, 4:2:0, closed GOP, faststart; AAC-LC 48 kHz. Сохранять кадровую частоту исходника | [Рекомендации загрузки][yt-encoding] |
| Загрузка | `videos.insert`, resumable upload; chunks кратны 256 KiB, кроме последнего; допустимый размер файла до 256 GB | [Метод загрузки][yt-insert], [Resumable protocol][yt-resumable] |
| Название / описание | Название до 100 символов; описание до 5000 байт UTF-8, учитывать многобайтную кириллицу | [Video resource][yt-videos] |
| Отложенная публикация | `status.publishAt` требует `privacyStatus=private` и ролик, который ещё не был опубликован | [Video status][yt-videos] |
| Детская аудитория | `selfDeclaredMadeForKids` определяется содержанием; для нашего недетского образовательного пилота — `false`, а не универсальное правило для всех роликов | [Video status][yt-videos] |
| Канал | OAuth владельца/управляющего, отдельное подключение нужного канала; ключ API не заменяет согласие | [Подключение][yt-oauth] |

**Текущие квоты проекта:** 100 вызовов `videos.insert`/сутки по 1 единице в отдельном bucket загрузок; 100 вызовов `search.list`/сутки по 1 в отдельном bucket поиска; 10 000 единиц/сутки для остальных методов. `channels.list`, `videos.list`, `comments.list`, `commentThreads.list` — по 1; запись комментария — 50. Сброс в полночь Pacific Time, с переходами на летнее время; московская дата не подходит для учёта. Неудачные запросы также расходуют квоту. ([Таблица 08.10.2026][yt-quota], [Переход 01.06.2026][yt-history])

Наш расчёт: пилот — 1 загрузка в день, 10 каналов — 10 загрузок в день из общей квоты 100. До 100 роликов возможно только при 100 успешных вызовах без повторов и без дополнительных ограничений каналов; это не гарантия 100 публичных роликов. Метрики и комментарии расходуют отдельные 10 000 единиц. Не используем старый расчёт `10000 / 1600 = 6`. Не создаём дополнительные проекты для обхода квот. ([Стоимость и отдельные buckets][yt-quota], [API policies][yt-policies])

### OAuth и аудит — разные проверки

Для нашей ссылки нужны `youtube.upload`, `youtube.readonly`, `youtube.force-ssl` и `yt-analytics.readonly` с префиксом `https://www.googleapis.com/auth/`. Права на комментарии шире загрузки; показываем владельцу назначение. ([YouTube scopes][yt-oauth], [Analytics scopes][yt-analytics])

External + Testing выдаёт refresh token на **7 дней** для этих прав. До постоянного подключения переводим Audience в **In production** и получаем новое согласие. Для личного приложения одного владельца OAuth verification можно не проходить, остаётся предупреждение и лимит пользователей; это не гарантия бессрочного токена. Desktop app использует локальный HTTP loopback, предпочтительно `127.0.0.1` с портом; официальный поток предполагает локальный приёмник и PKCE. В нашем проекте локального приёмника нет: владелец вручную передаёт полный адрес с `code` и `state`, даже после ошибки соединения; ссылка auth действует 30 минут. Google OOB отменён. ([Audience][google-audience], [Личное использование][google-personal], [Desktop OAuth][google-desktop], [Срок токена][google-tokens])

**Аудит заранее ради публичности не требуется; проверяем первый пилотный ролик.** Страница `videos.insert` от 08.10.2026 говорит, что непроверенные проекты **не ограничены private**; сводка страницы `Videos` ещё утверждает обратное. Следуем актуальному описанию метода, но проверяем возвращённые `status.privacyStatus` и статус обработки. `private` вопреки `public` — несостоявшаяся публичная публикация, но не доказанная причина «не прошёл аудит»: сначала проверить настройки канала и ответ поддержки. Не загружать повторно вслепую. Аудит для увеличения квот или по запросу YouTube остаётся отдельным процессом; официальный гарантированный срок не указан. ([Метод][yt-insert], [Сводка][yt-videos], [Аудит][yt-audit], [Форма][yt-audit-form])

## Telegram

Владелец уже подключил @your_factory_bot **12.10.2026**: chat_id сохранён в `SECRETS/telegram.json`, webhook снят. Отправка `sendMessage` не требует входящего webhook. Предупреждения/сбои — сразу с повтором одинакового события не чаще раза в 6 часов; обычные публикации — в тихую сводку в 09:00 МСК. Если бот замолчал, владелец разблокирует его и отправляет `/start`, затем администратор проверяет доставку командой `net notify test`. ([Справка владельцу](owner-telegram.md), [Bot API][tg-send], [CONTRACTS §4 и §10](../network/CONTRACTS.md))

## Отметки ИИ-контента

- **Instagram:** с **22.06.2026** есть `is_ai_generated=true` при создании контейнера; доступно с обоими вариантами Login. Для карусели поле ставится **только у родителя**, у детей вызовет ошибку; для Reels — у его контейнера. Для синтетической героини включаем отметку по решению проекта. ([Changelog 2026][ig-changelog], [AI Content][ig-publish])
- **YouTube:** выставляем `status.containsSyntheticMedia=true` в `part=status` для роликов с реалистичным синтетическим ведущим. Площадка требует раскрытия реалистичных значимых изменений/генерации; использование ИИ только для сценария, субтитров или мелких правок само по себе не требует отметки. Отметка не отменяет остальные правила. ([Video resource][yt-videos], [Раскрытие использования ИИ][yt-ai])
- Текст «создано с ИИ» в подписи не заменяет API-поле. Сверяем видимую метку после разрешённой тестовой публикации. Для Instagram требования справки к обязательности раскрытия надо дополнительно прочитать в браузере: help.instagram.com здесь возвращает только заголовок, обязательность для любой картинки с ИИ не утверждаем.

## Оригинальность, повторы и запрещённые действия

YouTube исключает из монетизации массовый повторяющийся контент и повторное использование чужого материала без существенного собственного объяснения или переработки; политика применяется ко всему каналу. Даже разрешение автора не гарантирует монетизацию. Это отдельно от удаления за спам и от авторских прав. Для Instagram неоригинальность влияет на рекомендации; актуальный текст [правил рекомендаций][ig-recommendations] здесь получить не удалось, поэтому количественные пороги репостов не устанавливаем. ([YouTube monetization][yt-monetization])

**Решение нашего конвейера:** донор — источник темы, а не файл для копирования; добавляем собственные объяснения, примеры, структуру, визуалы и выводы. Менять только имя аккаунта, скорость, голос, рамку или подпись недостаточно. Один донор используется один раз во всей сети; на одном аккаунте карусель и ролик в день — про разные инструменты. Это снижает повторяемость, но не гарантирует одобрение рекомендаций или монетизации. ([CONTRACTS §1](../network/CONTRACTS.md), [Содержательная разница][yt-monetization])

Запрещено в проекте и/или правилами площадок:

- Автоматизировать интерфейс браузера, обходить ограничения или подменять личность приложения; наш проект прямо разрешает публикацию только официальными API. Это не запрет разрешённых API-расписаний. ([CONTRACTS §1](../network/CONTRACTS.md), [YouTube API policies][yt-policies], [Meta Platform Terms от 03.02.2026][meta-terms])
- Скрапить YouTube без разрешения, накручивать просмотры/лайки/подписки или прятать использование API; не считать вход в браузере разрешением на сбор данных. ([YouTube API policies][yt-policies])
- Публиковать спам, обманные ссылки и вводящие в заблуждение материалы; варианты должны иметь пользу, а не маскировать массовые копии. ([Spam Policy][yt-spam], [Monetization policies][yt-monetization])
- Использовать чужие материалы без соответствующих прав; ИИ-отметка и переработка не дают автоматической лицензии. ([Авторские права][yt-copyright], [Meta Terms][meta-terms])
- Запрашивать пароли YouTube/Instagram у владельца вместо официального согласия, выкладывать токены и App Secret в код или общие чаты. Передача Google credentials администратору допустима только как представителю владельца с письменной обязанностью конфиденциальности. ([OAuth policies][google-policies], [YouTube API policies][yt-policies], [Meta Secret][ig-login])

Автономное расписание не отменяет контроль владельца: должны быть понятные настройки каналов, видимости и расписания, возможность остановить конвейер и отозвать доступ. Владельцу нужно явно согласиться с автоматическими действиями и изменениями заголовков/описаний; одно OAuth-согласие не заменяет все требования к интерфейсу. Публичная политика конфиденциальности и доступ проверяющих потребуются для аудита; существование этих функций нужно подтвердить, а не заявлять в анкете заранее. ([User control и write operations][yt-policies])

## Перед запуском проверяющему

1. После слияния fix-meta-auth сверь Facebook-домен ссылки, окончательные права, `api=facebook` и связку Instagram/Page; redirect в Facebook Login for Business должен точно совпадать с `instagram-app.json → redirect_uri`. ([Facebook Login][ig-login], [Подключение][ig-api])
2. Проверь прямую загрузку локальных Reels и бесшумных видео-каруселей 1080×1350 через rupload на пилоте, а также выбранный кадр обложки. ([Content Publishing][ig-publish])
3. Проверь ИИ-поля, видимые метки, публичность и Shorts-классификацию по результатам отдельно разрешённого теста. ([AI Content][ig-publish], [YouTube AI][yt-ai], [Shorts][yt-shorts])
4. Сверь Google Desktop JSON с разделом `installed`, четыре scopes, PKCE, offline и полный callback с code/state; redirect — первый `installed.redirect_uris`, а без списка `http://127.0.0.1:8765/`. ([Desktop OAuth][google-desktop])
5. Проверь фактические квоты в Cloud Console, `privacyStatus`/обработку первого Shorts и после слота — расписанный ролик; неожиданный private разбирать без повторной загрузки. ([Квоты][yt-quota], [Метод][yt-insert])
6. Проверь фактический `content_publishing_limit` и приём видео-детей карусели; прочитай недоступные здесь разделы справки Instagram о профессиональном аккаунте, оригинальности и раскрытии ИИ.
7. Для Telegram проверь службы уведомлений и сохранённый chat_id без вывода секретов; тест доставки — `net notify test`, он отправляет одно сообщение.

## Что прислать проверяющему

- [ ] Результаты сверки прав, обратных адресов и квот, без секретов.
- [ ] После отдельно разрешённого теста — ссылки на публикации, их видимость, формат и наличие ИИ-метки.
- [ ] Результат теста Telegram; тексты недоступных разделов справки и решение по лимиту/видео-детям Instagram.

[ig-api]: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/get-started
[ig-overview]: https://developers.facebook.com/documentation/instagram-platform/overview
[ig-review]: https://developers.facebook.com/documentation/instagram-platform/app-review
[ig-messaging]: https://developers.facebook.com/documentation/business-messaging/instagram-messaging/get-started
[ig-messaging-overview]: https://developers.facebook.com/documentation/business-messaging/instagram-messaging/overview
[ig-modes]: https://developers.facebook.com/documentation/development/build-and-test/app-modes
[ig-login]: https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-login-for-instagram
[ig-insights]: https://developers.facebook.com/documentation/instagram-platform/insights
[ig-publish]: https://developers.facebook.com/documentation/instagram-platform/content-publishing
[ig-media]: https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media
[ig-resumable]: https://developers.facebook.com/documentation/instagram-platform/content-publishing/resumable-uploads
[ig-changelog]: https://developers.facebook.com/documentation/instagram-platform/changelog
[ig-recommendations]: https://help.instagram.com/313829416281232
[yt-shorts]: https://support.google.com/youtube/answer/15424877?hl=en
[yt-encoding]: https://support.google.com/youtube/answer/1722171?hl=en
[yt-insert]: https://developers.google.com/youtube/v3/docs/videos/insert
[yt-resumable]: https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol
[yt-videos]: https://developers.google.com/youtube/v3/docs/videos
[yt-quota]: https://developers.google.com/youtube/v3/determine_quota_cost
[yt-history]: https://developers.google.com/youtube/v3/revision_history
[yt-oauth]: https://developers.google.com/youtube/v3/guides/auth/installed-apps
[yt-analytics]: https://developers.google.com/youtube/analytics/reference/reports/query
[google-audience]: https://support.google.com/cloud/answer/15549945?hl=en
[google-personal]: https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification#exceptions
[google-desktop]: https://developers.google.com/identity/protocols/oauth2/native-app
[tg-send]: https://core.telegram.org/bots/api#sendmessage
[google-policies]: https://developers.google.com/identity/protocols/oauth2/policies
[google-tokens]: https://developers.google.com/identity/protocols/oauth2#expiration
[yt-audit]: https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits
[yt-audit-form]: https://support.google.com/youtube/contact/yt_api_form
[yt-ai]: https://support.google.com/youtube/answer/14328491?hl=en
[yt-monetization]: https://support.google.com/youtube/answer/1311392?hl=en
[yt-spam]: https://support.google.com/youtube/answer/2801973?hl=en
[yt-copyright]: https://support.google.com/youtube/answer/2797466?hl=en
[yt-policies]: https://developers.google.com/youtube/terms/developer-policies
[meta-terms]: https://developers.facebook.com/terms/
