#!/bin/sh
# Owner 2026-10-12: preview by default; install and enabling timers are separate actions.
set -eu

case "${1-}" in
    "")
        cat <<'PLAN'
План установки (изменений нет):
  sh deploy/install.sh --apply
  Код network/, bin/net, deploy/, docs/ → /opt/video-factory-network.
  Прежний код → /opt/video-factory-network.prev-<UTC>.
  /usr/local/sbin/net → /opt/video-factory-network/bin/net (0755).
  /srv/video-factory/network и state/plans/releases/logs → root:factory 0750.
  /var/lib/video-factory/network-secrets → root:root 0700.
  net accounts init-pilot: создать карточку, только если accounts.json отсутствует.
  9 пар юнитов → /etc/systemd/system; systemctl daemon-reload.
  Таймеры не включать и не запускать.
После проверки: sh deploy/install.sh --enable-timers (включить и запустить 10 таймеров).
PLAN
        exit 0
        ;;
    --apply|--enable-timers) action=$1 ;;
    *) printf '%s\n' 'Используйте: install.sh [--apply | --enable-timers]' >&2; exit 2 ;;
esac
if [ "$#" -ne 1 ]; then
    printf '%s\n' 'Выберите одно действие: --apply или --enable-timers.' >&2
    exit 2
fi
if [ "$(id -u)" -ne 0 ]; then
    printf '%s\n' 'Это действие выполняется от root.' >&2
    exit 1
fi

timers="net-tick.timer net-donors.timer net-plan.timer net-monitor.timer net-autoreply.timer net-stats.timer net-channels.timer net-summary.timer net-cleanup.timer net-auth-refresh.timer"
target=/opt/video-factory-network
data=/srv/video-factory/network
secrets=/var/lib/video-factory/network-secrets
units=/etc/systemd/system

if [ "$action" = --enable-timers ]; then
    if [ ! -x "$target/bin/net" ] || [ ! -L /usr/local/sbin/net ]; then
        printf '%s\n' 'Сначала выполните --apply и проверьте установку.' >&2
        exit 1
    fi
    for timer in $timers; do
        if [ ! -f "$units/$timer" ] || [ ! -f "$units/${timer%.timer}.service" ]; then
            printf '%s\n' "Не установлен юнит $timer; включение отменено." >&2
            exit 1
        fi
    done
    systemctl enable --now $timers
    # owner 2026-10-23: the week ahead is refilled as soon as the owner changes the donor base
    if [ -f "$units/net-week.path" ]; then systemctl enable --now net-week.path; fi
    printf '%s\n' 'Включены 10 таймеров сети.'
    exit 0
fi

source_file=$(readlink -f "$0")
source_dir=$(dirname "$(dirname "$source_file")")
getent group factory >/dev/null
test -f "$source_dir/network/cli.py"
test -f "$source_dir/bin/net"
for timer in $timers; do
    test -f "$source_dir/deploy/$timer"
    test -f "$source_dir/deploy/${timer%.timer}.service"
done

# Stage a complete code tree before moving the previous installation.
staging=$(mktemp -d /opt/.video-factory-network.XXXXXX)
trap 'if [ -n "$staging" ]; then rm -rf -- "$staging"; fi' EXIT HUP INT TERM
cp -a "$source_dir/network" "$staging/network"
install -d -m 0755 "$staging/bin"
install -m 0755 "$source_dir/bin/net" "$staging/bin/net"
cp -a "$source_dir/deploy" "$staging/deploy"
cp -a "$source_dir/docs" "$staging/docs"
chmod 0755 "$staging" "$staging/deploy/install.sh"
chown -R root:root "$staging"
chmod -R go-w "$staging"
if [ -e "$target" ] || [ -L "$target" ]; then
    backup="$target.prev-$(date -u +%Y%m%dT%H%M%SZ)"
    if [ -e "$backup" ] || [ -L "$backup" ]; then
        printf '%s\n' "Бэкап уже существует: $backup" >&2
        exit 1
    fi
    mv -- "$target" "$backup"
    printf '%s\n' "Прежний код: $backup"
fi
mv -- "$staging" "$target"
staging=''
ln -sfn "$target/bin/net" /usr/local/sbin/net
# setgid: files the root jobs create stay group factory (crs reads briefs, the panel reads the registry)
install -d -o root -g factory -m 2750 "$data" "$data/state" "$data/plans" "$data/releases" "$data/logs"
chgrp -R factory "$data"
find "$data" -type d -exec chmod g+s {} +
# owner 14.10: the panel's start/stop switch — the one place the panel (factory) writes
install -d -o root -g factory -m 2770 "$data/control"
# the panel runs with ProtectSystem=strict: let it write only the switch folder (14.10: «сервер временно недоступен»)
install -d -m 0755 /etc/systemd/system/video-factory-studio.service.d
printf '[Service]\nReadWritePaths=%s\n' "$data/control" > /etc/systemd/system/video-factory-studio.service.d/network-control.conf
install -d -o root -g root -m 0700 "$secrets"
(
    umask 0027
    NET_DATA="$data" NET_SECRETS="$secrets" "$target/bin/net" accounts init-pilot
)
chown root:factory "$data/accounts.json"
chmod 0640 "$data/accounts.json"
for timer in $timers; do
    install -o root -g root -m 0644 "$target/deploy/$timer" "$units/$timer"
    install -o root -g root -m 0644 "$target/deploy/${timer%.timer}.service" "$units/${timer%.timer}.service"
done
for unit in net-week.path net-week.service; do
    install -o root -g root -m 0644 "$target/deploy/$unit" "$units/$unit"
done
systemctl daemon-reload
printf '%s\n' 'Установлено. Таймеры не включались; проверьте перед --enable-timers.'
