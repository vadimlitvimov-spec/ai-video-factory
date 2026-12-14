"""Remove heavy media of published network releases, keeping texts and receipts.

Owner 2026-10-11: clean every two days, never touch unpublished or foreign orders.
The latest publication must exceed cleanup_after_days; retries must be resolved.
Only known work folders are selected. Symlinks are kept and never followed.
"""
import argparse
import datetime as dt
import errno
import os
from pathlib import Path
import re
import stat
import subprocess

from network import common, registry

MEDIA = {'.mp4', '.mov', '.mkv', '.webm', '.avi', '.m4v', '.mp3', '.wav',
         '.m4a', '.aac', '.ogg', '.flac', '.png', '.jpg', '.jpeg', '.webp',
         '.gif', '.avif', '.svg'}
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*')
SLUG = re.compile(r'net-[A-Za-z0-9][A-Za-z0-9_-]*')


def _roots(release):
    slug, rid = release.get('order_slug'), release['id']
    mode = release.get('order_mode')
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        return None
    if not isinstance(rid, str) or not NAME.fullmatch(rid):
        return None
    if mode not in ('carousel', 'own-broll'):
        return None
    base = common.CAROUSEL_JOBS if mode == 'carousel' else common.OBR_JOBS
    roots = (base / slug, common.RELEASES / rid)
    for root in roots:
        if root.is_symlink() or not root.resolve().is_relative_to(root.parent.resolve()):
            return None
        if root.exists() and not root.is_dir():
            return None
    return roots


def _eligible(release, publications, cutoff, retries, clock=None):
    if release['state'] != 'published' or not publications:
        return False
    if all(p.get('cleaned_at') for p in publications):
        return False
    if clock is not None and release.get('slot_at'):
        try:
            slot = common.parse(release['slot_at'])
        except (ValueError, TypeError):
            return False
        if slot is not None and slot > clock:
            return False
    stamps = []
    for pub in publications:
        state = pub['state']
        # Owner 2026-12-07: keep media whenever any platform is still failed (not yet published or skipped).
        if state not in ('published', 'skipped'):
            return False
        if state == 'published':
            try:
                stamp = common.parse(pub.get('published_at'))
                if stamp is None:
                    return False
                stamps.append(stamp)
            except (ValueError, TypeError):
                return False
    return bool(stamps) and max(stamps) < cutoff


def _slug_in_use(release, cutoff, conn=None):
    """True if another release still relies on the same order_slug (unpublished, failed pub, or newer than cutoff)."""
    slug = release.get('order_slug')
    if not slug:
        return False
    own = conn is None
    conn = registry.connect() if own else conn
    try:
        others = conn.execute(
            'SELECT id, state FROM releases WHERE order_slug=? AND id!=?',
            (slug, release['id']),
        ).fetchall()
        for other in others:
            if other['state'] in ('skipped', 'failed'):
                continue
            if other['state'] != 'published':
                return True
            pubs = registry.publications(release_id=other['id'], conn=conn)
            if not pubs:
                return True
            stamps = []
            for pub in pubs:
                if pub['state'] not in ('published', 'skipped'):
                    return True
                if pub['state'] == 'published':
                    try:
                        stamp = common.parse(pub.get('published_at'))
                    except (ValueError, TypeError):
                        return True
                    if stamp is None:
                        return True
                    stamps.append(stamp)
            if not stamps or max(stamps) >= cutoff:
                return True
        return False
    finally:
        if own:
            conn.close()


def _safe(root, path):
    """Reject links at every level before checking the resolved boundary."""
    try:
        relative = path.relative_to(root)
        current = root
        for part in (None, *relative.parts):
            if part is not None:
                current /= part
            if current.is_symlink():
                return False
        return path.resolve().is_relative_to(root.resolve())
    except (OSError, RuntimeError, ValueError):
        return False


def _inventory(root, mode):
    files, directories = [], []
    if mode == 'carousel':
        whole = {'build'}
        partial = {'out', 'review', 'media', 'shots', 'donor'}
    elif mode == 'own-broll':
        whole = {'broll', 'final', 'renders', 'render'}
        partial = {'avatar', 'voice', 'delivery', 'source', 'review', 'qa'}
    else:
        whole, partial = {'media'}, set()

    def visit(path, full=False):
        if not _safe(root, path):
            return
        try:
            info = path.lstat()
        except FileNotFoundError:
            return
        rel = path.relative_to(root)
        parts = rel.parts
        if mode == 'carousel' and parts[0] == 'review' and len(parts) == 2:
            full = (parts[1] == 'preview' or parts[1].startswith('slide-')
                    or parts[1] == '.stills' or parts[1].startswith('.stills-'))
        if stat.S_ISDIR(info.st_mode):
            for child in sorted(path.iterdir()):
                visit(child, full)
            if full:
                directories.append(str(path))
        elif stat.S_ISREG(info.st_mode):
            selected = full
            if not selected and mode == 'carousel':
                if parts[0] == 'out':
                    selected = len(parts) == 2 and path.suffix.lower() == '.mp4'
                elif parts[0] in ('media', 'shots', 'donor'):
                    selected = path.suffix.lower() in MEDIA
            elif not selected and mode == 'own-broll':
                if parts[0] == 'delivery':
                    selected = len(parts) == 2 and path.suffix.lower() == '.mp4'
                else:
                    selected = path.suffix.lower() in MEDIA
            if selected:
                files.append({'path': str(path), 'size': info.st_size})

    for name in sorted(whole | partial):
        visit(root / name, name in whole)
    return files, directories


def plan(now=None) -> list[dict]:
    """Return files with byte sizes and work directories, without deleting."""
    clock = common.parse(now) if now is not None else common.now()
    conf = common.config()
    cutoff = clock - dt.timedelta(days=float(conf['cleanup_after_days']))
    retries = int(conf['retries']['publish'])
    result = []
    for release in registry.releases(states='published'):
        pubs = registry.publications(release_id=release['id'])
        roots = _roots(release)
        if roots is None or not _eligible(release, pubs, cutoff, retries, clock) or _slug_in_use(release, cutoff):
            continue
        files, directories = _inventory(roots[0], release['order_mode'])
        extra_files, extra_dirs = _inventory(roots[1], 'release')
        files.extend(extra_files)
        directories.extend(extra_dirs)
        result.append({'release_id': release['id'], 'order_mode': release['order_mode'],
                       'order_slug': release['order_slug'],
                       'published_at': common.iso(max(common.parse(p['published_at'])
                                                     for p in pubs if p['state'] == 'published')),
                       'files': files, 'directories': directories,
                       'bytes': sum(f['size'] for f in files)})
    return result


def _active(mode, slug):
    """A missing unit is idle; an unavailable systemd is unsafe to clean."""
    if mode == 'carousel':
        unit = 'carousel-' + slug
    else:
        unit = 'own-broll-' + re.sub(r'[^a-z0-9-]', '-', slug.lower())[:80]
    try:
        proc = subprocess.run(['systemctl', 'is-active', unit], capture_output=True,
                              text=True, timeout=10, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return True
    return not (proc.returncode in (0, 3, 4)
                and proc.stdout.strip() in ('inactive', 'failed', 'unknown'))


def _remove(root, path, directory=False):
    """Use no-follow directory descriptors so a replaced parent cannot escape."""
    if not _safe(root, path):
        return 0, 0
    parts = path.relative_to(root).parts
    if not parts:
        return 0, 0
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    handles = []
    try:
        handles.append(os.open(root, flags))
        for part in parts[:-1]:
            handles.append(os.open(part, flags, dir_fd=handles[-1]))
        info = os.stat(parts[-1], dir_fd=handles[-1], follow_symlinks=False)
        if directory and stat.S_ISDIR(info.st_mode):
            try:
                os.rmdir(parts[-1], dir_fd=handles[-1])
            except OSError as error:
                if error.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                    raise
        elif not directory and stat.S_ISREG(info.st_mode):
            os.unlink(parts[-1], dir_fd=handles[-1])
            return 1, info.st_size
    except FileNotFoundError:
        pass
    except OSError as error:
        if error.errno not in (errno.ELOOP, errno.ENOTDIR):
            raise
    finally:
        for handle in reversed(handles):
            os.close(handle)
    return 0, 0


def apply(now=None) -> dict:
    """Apply a fresh plan, rechecking publications and unit before each order."""
    clock = common.parse(now) if now is not None else common.now()
    summary = {'releases': 0, 'files': 0, 'freed_gb': 0.0}
    freed, errors = 0, []
    with common.lock('cleanup') as acquired:
        if not acquired:
            return summary
        # Serialize with network production/publication.
        with common.lock('tick') as idle:
            if not idle:
                return summary
            conf = common.config()
            cutoff = clock - dt.timedelta(days=float(conf['cleanup_after_days']))
            for item in plan(clock):
                try:
                    with registry.tx() as conn:
                        release = registry.get_release(item['release_id'], conn=conn)
                        pubs = registry.publications(release_id=item['release_id'], conn=conn)
                        roots = _roots(release)
                        if (roots is None
                                or not _eligible(release, pubs, cutoff, int(conf['retries']['publish']), clock)
                                or _slug_in_use(release, cutoff, conn=conn)
                                or _active(release['order_mode'], release['order_slug'])):
                            continue
                        # Rebuild the inventory instead of trusting saved paths.
                        files, dirs = _inventory(roots[0], release['order_mode'])
                        more, more_dirs = _inventory(roots[1], 'release')
                        for entry in files + more:
                            path = Path(entry['path'])
                            root = roots[0] if path.is_relative_to(roots[0]) else roots[1]
                            count, size = _remove(root, path)
                            summary['files'] += count
                            freed += size
                        for name in dirs + more_dirs:
                            path = Path(name)
                            root = roots[0] if path.is_relative_to(roots[0]) else roots[1]
                            _remove(root, path, directory=True)
                        for pub in pubs:
                            registry.set_publication(pub['id'], conn=conn, cleaned_at=common.iso(clock))
                    summary['releases'] += 1
                except OSError as error:
                    # Keep cleaned_at empty so a partial deletion can be retried.
                    errors.append({'release_id': item['release_id'], 'error': type(error).__name__})
            summary['freed_gb'] = round(freed / 1024 ** 3, 6)
            registry.emit('cleanup_done',
                          f"Очистка: {summary['releases']} выпусков, {summary['files']} файлов, "
                          f"{summary['freed_gb']:.3f} ГБ.",
                          level='info', **summary, errors=errors)
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='net cleanup')
    parser.add_argument('--apply', action='store_true', help='Удалить файлы по плану')
    args = parser.parse_args(argv)
    return common.say(apply() if args.apply else plan())


if __name__ == '__main__':
    raise SystemExit(main())
