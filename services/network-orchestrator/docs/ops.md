# Управление сетью аккаунтов

Команды запускать от root с группой factory: `sudo -g factory net status`.
Службы уже работают как root:factory, с Nice=5 и umask 0027.
Код: `/opt/video-factory-network`; данные: `/srv/video-factory/network`.
Секреты: `/var/lib/video-factory/network-secrets`, root:root 0700; содержимое в журналы не выводить.

## Установка

`sh deploy/install.sh` только печатает план. `sudo sh deploy/install.sh --apply` устанавливает код,
ссылку `/usr/local/sbin/net`, папки, карточку пилота и 9 пар юнитов. Старый код сохраняется в
`/opt/video-factory-network.prev-<UTC>`. Существующий accounts.json сохраняется.
Таймеры эта команда не включает и не запускает; ранее включённые таймеры остаются включёнными.
Перед обновлением остановить таймеры и дождаться завершения служб.

После проверки владелец отдельно выполняет:
`sudo sh /opt/video-factory-network/deploy/install.sh --enable-timers`.
Persistent-таймеры при включении могут сразу выполнить пропущенный запуск.

## Команды

- `net accounts list`, `net accounts show miss`, `net accounts validate`, `net accounts init-pilot`.
- `net donors collect`, `net donors screen`, `net donors pick [--date YYYY-MM-DD]`.
- `net plan [--date YYYY-MM-DD]`, `net tick`.
- `net monitor` (лимиты, заказы, кредиты и голос), `net notify`, `net notify summary`.
- `net autoreply`, `net stats`, `net auth status`, `net auth refresh`.
- `net cleanup` — план; `net cleanup --apply` — очистка.
- `net status` — карточки, состояния выпусков за сегодня по Москве, публикации, последние 10 событий и limits.json.

В status publications содержит весь реестр; publications.today — публикации выпусков с сегодняшней датой.
Отсутствующий рабочий модуль затрагивает только свой раздел и даёт JSON-ошибку с ненулевым кодом.
Занятый замок tick даёт код 0 без вывода. Ошибка producer не мешает publisher; общий код при сбое — 1.

## Расписание

В каждом OnCalendar указан Europe/Moscow; системная зона сервера UTC не влияет на слоты.

| Юнит | По Москве | Persistent |
|---|---|---|
| net-tick | каждую минуту | нет |
| net-donors | 03:00, collect → screen | да |
| net-plan | 05:00, pick → plan | да |
| net-monitor | каждые 5 минут, monitor → notify | нет |
| net-autoreply | каждые 5 минут | нет |
| net-stats | каждый час, в :00 | нет |
| net-summary | 09:00 | да |
| net-cleanup | 04:30 раз в 2 дня, от 12.10.2026 | да |
| net-auth-refresh | 06:00 | да |

Cleanup-таймер проверяет условие ежедневно, но ExecCondition разрешает очистку только через день.
Отсчёт идёт по целым дням от 12.10.2026, поэтому границы месяцев не дают два запуска подряд.
В составных службах следующая команда запускается только при успехе предыдущей.

## Журналы и остановка

`journalctl -u net-tick.service -n 50 --no-pager`; другие службы — по имени из таблицы.
Один JSON-итог каждого tick: `/srv/video-factory/network/logs/tick.log`; ротация в `tick.log.1`
при превышении 20 МиБ. Лимиты: `state/limits.json`; планы: `plans/`; материалы: `releases/`.
`systemctl list-timers 'net-*.timer' --all` показывает расписание.

Остановить все таймеры: `sudo systemctl stop 'net-*.timer'`.
Если нужно остановить уже выполняющиеся команды: `sudo systemctl stop 'net-*.service'`.
Заказы carousel/own-broll в отдельных службах этой командой не останавливаются.
Отключить автозапуск: `sudo systemctl disable 'net-*.timer'`.

## Сухой прогон

`sudo -g factory env NET_DRY_RUN=1 NET_FAKE_PLATFORMS=1 net tick`.
Для изоляции от живого реестра добавить `NET_DATA=/srv/video-factory/network-dry`.
Эти флаги подменяют публикации и отправку бота; производство и сбор доноров могут создавать заказы,
читать внешние источники и расходовать кредиты. Полностью без сети — unittest с подменами.
Для сухой проверки служб создать drop-in нужной .service с Environment=NET_DRY_RUN=1,
Environment=NET_FAKE_PLATFORMS=1 и Environment=NET_DATA=/srv/video-factory/network-dry,
затем выполнить `systemctl daemon-reload`; таймеры в это время остановлены.
Секреты в Environment/EnvironmentFile юнитов не передавать.
