"""Explicit one-off publication of a completed local video. No scheduler or retries."""
import argparse
import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path

from network import accounts, auth, common, platforms, registry


class Refused(ValueError):
    """Public diagnostics. Provider responses may contain credentials."""


def _jobs():
    if not os.getenv('NET_OBR_JOBS') and os.getenv('OWN_BROLL_ROOT'):
        return Path(os.environ['OWN_BROLL_ROOT']) / 'jobs'
    return common.OBR_JOBS


def _delivery(slug, account=None):
    if not re.fullmatch(r'local-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', slug):
        raise Refused('Укажите полный идентификатор заказа local-UUID.')
    root = _jobs()
    folder = root / slug
    video = folder / 'delivery' / 'final.mp4'
    job, status, review = folder / 'job.json', folder / 'status.json', video.parent / 'review.json'
    if (folder.is_symlink() or video.parent.is_symlink()
            or any(p.is_symlink() or not p.is_file() for p in (job, status, review, video))
            or any((root.parent / sub / (slug + '.json')).exists() for sub in ('trash', 'purged'))):
        raise Refused('Готовый локальный ролик вне корзины не найден.')
    data = common.read_json(job, {})
    if (data.get('slug') != slug or data.get('engine_profile') != 'local' or data.get('local_format') != 'video'
            or common.read_json(status, {}).get('state') != 'completed' or not video.stat().st_size):
        raise Refused('Нужен завершённый локальный видеозаказ.')
    for owner in (data.get('account'), data.get('request', {}).get('account')):
        if account and owner and owner != account:
            raise Refused('Заказ закреплён за другой карточкой.')
    return video, common.read_json(review, {}).get('video_sha256'), data


def _list():
    jobs = []
    for folder in _jobs().glob('local-*'):
        try:
            _, _, job = _delivery(folder.name)
        except (Refused, OSError, TypeError, AttributeError):
            continue
        jobs.append({field: job.get(field) for field in ('slug', 'title', 'account', 'created_at')})
    return sorted(jobs, key=lambda row: str(row['created_at']), reverse=True)


def _metadata(args):
    title = args.title.strip()
    if not title:
        raise Refused('Укажите название ролика.')
    if args.platform == 'instagram':
        caption = (title + '\n\n' + args.description).rstrip()
        if len(caption) > 2200:
            raise Refused('Подпись Instagram длиннее 2200 символов.')
        return {'caption': caption}
    if len(title) > 100 or len(args.description.encode()) > 5000 or re.search('[<>]', title + args.description):
        raise Refused('YouTube допускает заголовок до 100 знаков и описание до 5000 байт без < и >.')
    return {'title': title, 'description': args.description, 'privacy_status': 'public',
            'contains_synthetic_media': True}


def _publish(args, item, digest):
    account, platform, slug = args.account, args.platform, args.slug
    card = accounts.get(account)
    if not card or not common.ID.fullmatch(account) or accounts.validate(card) or card['status'] == 'paused':
        raise Refused('Нужна действующая карточка. Проверьте vf-net accounts validate.')
    fmt = dict(registry.FORMATS['video'])[platform]
    field = 'channel_id' if platform == 'youtube' else 'user_id'
    target = card.get('platforms', {}).get(platform, {}).get(field)
    linked = bool(target and (platform, fmt) in accounts.formats(card, 'video'))
    result = dict(slug=slug, account=account, platform=platform, target=target, linked=linked,
                  sha256=digest, dry_run=not args.confirm)
    key = 'local-upload:' + slug
    record = registry.kv_get(key, {'account': account, 'sha256': digest})
    if record['account'] != account or record['sha256'] != digest:
        raise Refused('Для этого заказа уже закреплена другая карточка или версия файла.')
    if platform in record:
        previous = record[platform]
        if previous.get('state') != 'published':
            raise Refused('Предыдущая отправка не подтверждена. Проверьте канал вручную. Повтор заблокирован.')
        return dict(result, **previous, reused=True, ok=True)
    if not args.confirm:
        return dict(result, ok=True, state='preview')
    if os.getenv('NET_DRY_RUN') != '0' or os.getenv('NET_FAKE_PLATFORMS') == '1':
        raise Refused('Отправка выключена. Требуются --confirm и NET_DRY_RUN=0 для этой команды.')
    if not common.running():
        raise Refused('Отправка остановлена в настройках сети.')
    if not linked:
        raise Refused('Сначала привяжите канал через vf-net accounts link.')
    token = auth.token(platform, account) or {}
    if str(token.get(field)) != str(target):
        raise Refused('Канал OAuth не совпадает с карточкой. Проверьте vf-net auth status.')
    if platform == 'instagram' and token.get('api') not in ('facebook', 'facebook_login', 'facebook-login',
                                                            'graph.facebook.com'):
        raise Refused('Для прямой отправки локального видео подключите Instagram через Facebook Login.')
    adapter = platforms.get(platform)
    if not adapter.check_access(card).get('ok'):
        raise Refused('Не удалось подтвердить доступ к каналу. Проверьте настройки OAuth и квоту.')
    # Commit the attempt BEFORE the upload. A crash or timeout can mean the provider accepted it.
    record[platform] = {'state': 'sending', 'target': target, 'at': common.iso()}
    registry.kv_set(key, record)
    try:
        sent = adapter.publish(fmt, item, card, dry_run=False)
    except Exception:
        sent = {}
    ok = bool(sent.get('ok') and sent.get('remote_id'))
    receipt = dict(state='published' if ok else 'unknown', target=target, at=common.iso(),
                   remote_id=sent.get('remote_id'), permalink=sent.get('permalink'))
    record[platform] = receipt
    registry.kv_set(key, record)
    if not ok:
        raise Refused('Площадка не подтвердила публикацию. Проверьте канал вручную. Повтор заблокирован.')
    return {**result, **receipt, 'ok': True, 'reused': False}


def run(args):
    item = _metadata(args)
    video, expected, _ = _delivery(args.slug, args.account)
    if args.platform == 'instagram':
        from network.platforms import instagram
        try:
            instagram._validate('reels', dict(item, video=str(video)))
        except instagram.Failure as exc:
            raise Refused(str(exc)) from None
    with common.lock('publish-' + args.slug) as acquired:
        if not acquired:
            raise Refused('Этот ролик уже обрабатывается.')
        # Publish exactly the verified bytes, even if the user later deletes the order from the panel.
        with tempfile.TemporaryDirectory(prefix='vf-upload-') as tmp:
            source = video
            if args.confirm:
                source = Path(tmp) / 'final.mp4'
                shutil.copyfile(video, source)
            with source.open('rb') as f:
                digest = hashlib.file_digest(f, 'sha256').hexdigest()
            if digest != expected:
                raise Refused('Контрольная сумма MP4 не совпадает с результатом сборки.')
            return _publish(args, dict(item, video=str(source)), digest)


def main(argv):
    if argv == ['list']:
        return common.say({'ok': True, 'jobs': _list()})
    parser = argparse.ArgumentParser(prog='vf-net publish-local', allow_abbrev=False)
    parser.add_argument('slug')
    parser.add_argument('account')
    parser.add_argument('platform', choices=platforms.NAMES)
    parser.add_argument('--title', required=True)
    parser.add_argument('--description', default='')
    parser.add_argument('--confirm', action='store_true', help='Публично отправить ролик при NET_DRY_RUN=0')
    try:
        return common.say(run(parser.parse_args(argv)))
    except Refused as exc:
        return common.say({'ok': False, 'error': str(exc)}, 1)
