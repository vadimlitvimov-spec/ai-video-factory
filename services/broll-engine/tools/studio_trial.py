"""Пробы графики «Студии» на ОДИНАКОВЫХ входах (система v2, 22.11.2026) — ничего не публикует и не выдаёт.

Владелец: «сравни исходную и изменённую систему на одинаковых входных материалах… повторные запуски для оценки разброса».
Пробный заказ собирается из архивного (studio-archive/<slug>): тот же текст, слова, голос, материалы, слово для директа.
Выпуска в сети у него нет (job.json → trial: true, нет release), finish не зовётся: в delivery/ ничего не попадает,
журналы USED / MEMORY не пополняются, автоодобрение его не видит.

  python3 studio_trial.py make <архивный slug> <имя> [--v1]        собрать заказ trial-<имя> (v2 по умолчанию, --v1 — старая система)
  python3 studio_trial.py launch <trial-slug> --account <claude-acc> [--until concepts|staged|video]
                                                                   запустить юнитом systemd от factory (платно: лимит аккаунта Claude)
  python3 studio_trial.py run <trial-slug> [--until …]               то же в этом процессе (так зовёт launch)
  python3 studio_trial.py report <trial-slug> […]                    итог: этапы, выбранный замысел, правки, возвраты, расход, проверки
  python3 studio_trial.py pick <job-slug> <A|B|C>                    владелец выбрал замысел (job.json → studio_concept), потом «Продолжить»
  python3 studio_trial.py retry-staging <job-slug>                   ещё два круга правки постановки после остановки «не прошёл»
  python3 studio_trial.py blind <slug> [<slug> …]                    ролики (архив или пробы) → «D:\цех1\Проба системы v2 22.11\вслепую\» под
                                                                   случайными именами; ключ — /srv/video-factory/v2-eval/blind-key-*.json
  python3 studio_trial.py memory                                     кандидаты в память цеха (агенты их не читают)
  python3 studio_trial.py memory promote <slug> <номер строки>        перенести проверенный урок в studio/MEMORY-ceh.md
"""
import json
import os
import pwd
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, '/opt/video-factory-own-broll/tools')
STUDIO = Path('/srv/video-factory/studio-graphics')
ARCHIVE = Path('/srv/video-factory/studio-archive')
JOBS = Path('/srv/video-factory/projects/own-broll-mode/jobs')
ORDER_FILES = ('narration.txt', 'script.json', 'sources.md', 'assets.md', 'tool.md', 'words.txt', 'words-x1.txt', 'order.json')


def chown(path):
    try:
        u = pwd.getpwnam('factory')
        for root, dirs, files in os.walk(path):
            os.chown(root, u.pw_uid, u.pw_gid)
            for f in files:
                os.chown(os.path.join(root, f), u.pw_uid, u.pw_gid)
    except (KeyError, PermissionError):
        pass


def make(src, name, v1=False):
    slug = f'trial-{name}'
    a_ep = ARCHIVE / src / 'episodes' / src
    a_pub = ARCHIVE / src / 'public' / src
    if not a_ep.is_dir() or not (a_pub / 'vo.wav').is_file():
        raise SystemExit(f'в архиве нет {a_ep} или голоса {a_pub}/vo.wav')
    job, ep, pub = JOBS / slug, STUDIO / 'episodes' / slug, STUDIO / 'public' / slug
    for p in (job, ep, pub):
        if p.exists():
            raise SystemExit(f'{p} уже есть — другое имя пробы')
    (ep / 'order').mkdir(parents=True)
    for f in ORDER_FILES:
        if (a_ep / 'order' / f).is_file():
            shutil.copy2(a_ep / 'order' / f, ep / 'order' / f)
    for f in (a_ep / 'order').glob('donor-sheet-*.jpg'):
        shutil.copy2(f, ep / 'order' / f.name)
    order = json.loads((ep / 'order' / 'order.json').read_text(encoding='utf-8'))
    order.update(slug=slug, trial_of=src)
    (ep / 'order' / 'order.json').write_text(json.dumps(order, ensure_ascii=False, indent=1), encoding='utf-8')
    pub.mkdir(parents=True)
    shutil.copy2(a_pub / 'vo.wav', pub / 'vo.wav')
    if (a_pub / 'assets').is_dir():
        shutil.copytree(a_pub / 'assets', pub / 'assets')
    (job / 'voice').mkdir(parents=True)
    (job / 'broll').mkdir()
    (job / 'agent' / 'lite').mkdir(parents=True)
    words_x1 = ep / 'order' / 'words-x1.txt'
    if not words_x1.is_file():   # старые заказы: восстановить часы ×1 из часов ×speed
        k = float(order.get('speed') or 1.1)
        rows = [l.split('\t') for l in (ep / 'order' / 'words.txt').read_text(encoding='utf-8').splitlines() if l.strip()]
        words_x1.write_text(''.join(f'{r[0]}\t{float(r[1]) * k:.3f}\t{float(r[2]) * k:.3f}\t{r[3]}\n' for r in rows), encoding='utf-8')
    shutil.copy2(words_x1, job / 'voice' / 'words.txt')
    for f in ('script.json', 'narration.txt'):
        if (ep / 'order' / f).is_file():
            (job / 'script').mkdir(exist_ok=True)
            shutil.copy2(ep / 'order' / f, job / 'script' / f)
    jobj = {'slug': slug, 'pipeline': 'lite', 'studio_graphics': True, 'studio_v2': not v1, 'engine_profile': 'studio-claude',
            'trial': True, 'trial_of': src, 'account': order.get('account'), 'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}
    (job / 'job.json').write_text(json.dumps(jobj, ensure_ascii=False, indent=2), encoding='utf-8')
    (job / 'log.jsonl').write_text('', encoding='utf-8')
    for p in (job, ep, pub):
        chown(p)
    args = ['sudo', '-u', 'factory', 'node', 'scripts/factory-init.mjs', slug] + ([] if v1 else ['--v2'])
    p = subprocess.run(args, cwd=str(STUDIO), capture_output=True, text=True)
    if p.returncode:
        raise SystemExit('factory-init: ' + (p.stderr or p.stdout))
    print(p.stdout.strip())
    print(f'проба {slug}: {"v1 (старая система)" if v1 else "v2"} на входах {src}. Запуск (платно, лимит Claude): '
          f'python3 {__file__} launch {slug} --account <claude-acc-N> [--until concepts|staged|video]')


class Until(Exception):
    pass


def run(slug, until='video', account=None):
    import lite
    import claude_accounts
    import claude_run
    import studio_graphics as S
    import studio_v2 as V
    r = lite.Run(slug)
    job = r.load('job.json', {}) or {}
    if not job.get('trial'):
        raise SystemExit('это не пробный заказ (job.json → trial)')
    settings = claude_run.settings()
    if account:
        rec = claude_accounts.assignment(settings, str(r.d), existing_account=account)
        r.log('trial-account', account=rec.get('account'), asked=account)
        if rec.get('account') != account:   # проба идёт только на том аккаунте, который выбрал владелец
            raise SystemExit(f'проба закреплена за {rec.get("account")}, а не за {account} — не запускаю')
    r.log('trial-start', until=until, pipeline='v2' if V.enabled(r) else 'v1')
    began = time.time()
    try:
        if V.enabled(r):
            if until == 'concepts':
                V.prepare(r)
                S.taste(r)
                V.versions(r)
                g = V.Graphics(r)
                g.st.setdefault('phase', 'concepts')
                g.choose()
                g.summary_md(g.st['concepts'], g.st['choice'])
                g.adopt(g.st['ranking'][0])
                raise Until('замыслы и выбор')
            if until == 'staged':
                job['studio_hold_video'] = True
                (r.d / 'job.json').write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding='utf-8')
            V.graphics(r)
        else:
            if until == 'staged':
                job['studio_hold_video'] = True
                (r.d / 'job.json').write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding='utf-8')
            S.graphics(r)
        r.log('trial-done', minutes=round((time.time() - began) / 60, 1))
    except Until as e:
        r.log('trial-stop', at=str(e), minutes=round((time.time() - began) / 60, 1))
    except BaseException as e:  # noqa: BLE001
        r.log('trial-failed', error=str(e)[:800], minutes=round((time.time() - began) / 60, 1))
        raise


def launch(slug, account, until):
    if not account:
        raise SystemExit('--account обязателен: проба тратит лимит аккаунта Claude, выбирает владелец')
    unit = f'studio-{slug}'
    cmd = ['systemd-run', '--unit', unit, '--uid', 'factory', '--gid', 'factory', '--slice', 'vf-orders.slice',
           '--property', 'WorkingDirectory=/opt/video-factory-own-broll', '/usr/bin/python3', '-B', __file__, 'run', slug,
           '--until', until, '--account', account]
    subprocess.run(cmd, check=True)
    print(f'запущено: {unit} (journalctl -u {unit} -f; итог — python3 {__file__} report {slug})')


def report(slugs):
    for slug in slugs:
        d = JOBS / slug
        rows = [json.loads(l) for l in (d / 'log.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]
        use = [x for x in rows if x.get('stage') == 'studio-usage']
        req = sum(x.get('requests') or 0 for x in use)
        win = [(x.get('tag'), (x.get('window_before') or {}).get('five_hour'), (x.get('window_after') or {}).get('five_hour')) for x in use]
        st = json.loads((d / 'broll' / 'studio-status.json').read_text(encoding='utf-8')) if (d / 'broll' / 'studio-status.json').is_file() else {}
        v2 = json.loads((d / 'broll' / 'studio-v2.json').read_text(encoding='utf-8')) if (d / 'broll' / 'studio-v2.json').is_file() else {}
        prev = [x for x in rows if x.get('stage') == 'studio-preview']
        chk = [x for x in rows if x.get('stage') == 'studio-check']
        judge = [x for x in rows if x.get('stage') == 'studio-judge']
        q = STUDIO / 'out' / slug / 'v2' / 'quality.json'
        quality = json.loads(q.read_text(encoding='utf-8')) if q.is_file() else None
        out = {'slug': slug, 'status': st.get('status'), 'stage': st.get('stage'), 'reason': st.get('reason', '')[:300],
               'concept': v2.get('concept'), 'ranking': v2.get('ranking'), 'concept_switches': v2.get('switches', 0),
               'judge': [j.get('ranking') for j in judge], 'preview_runs': len(prev), 'preview_ok_first': bool(prev and prev[0].get('ok')),
               'stagefix_rounds': v2.get('stagefix', 0), 'check_returns': len(chk), 'requests': req, 'windows': win,
               'quality': None if not quality else {k: quality[k]['ok'] for k in ('technical', 'composition')}}
        print(json.dumps(out, ensure_ascii=False, indent=1))


def set_job(slug, **kv):
    p = JOBS / slug / 'job.json'
    job = json.loads(p.read_text(encoding='utf-8'))
    job.update(kv)
    p.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding='utf-8')
    print(slug, kv)


def retry_staging(slug):
    p = JOBS / slug / 'broll' / 'studio-v2.json'
    st = json.loads(p.read_text(encoding='utf-8'))
    st['stagefix'] = 0
    st['phase'] = 'preview' if st.get('phase') in ('preview', 'stage') else st.get('phase')
    p.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding='utf-8')
    print(slug, 'правка постановки: счётчик сброшен, «Продолжить» даст ещё два круга')


def memory(args):
    cand, mem = STUDIO / 'studio' / 'MEMORY-candidates.md', STUDIO / 'studio' / 'MEMORY-ceh.md'
    if not args:
        print(cand.read_text(encoding='utf-8') if cand.is_file() else 'кандидатов нет')
        return
    if args[0] == 'promote' and len(args) == 3:
        slug, n = args[1], int(args[2])
        block, inside = [], False
        for line in cand.read_text(encoding='utf-8').splitlines():
            if line.startswith('## '):
                inside = line.startswith(f'## {slug} ')
            elif inside and line.startswith('- '):
                block.append(line)
        if not 1 <= n <= len(block):
            raise SystemExit(f'у {slug} строк {len(block)}')
        text = mem.read_text(encoding='utf-8').rstrip() + f'\n- {block[n - 1][2:]} (проверено, из {slug}, {time.strftime("%Y-%m-%d")})\n'
        mem.write_text(text, encoding='utf-8')
        print('перенесено в MEMORY-ceh.md:', block[n - 1])


def blind(slugs):
    """Одинаковые критерии вслепую: владелец смотрит ролики, не зная, какая система и какая попытка."""
    import random
    import string
    dst = Path('/mnt/d/цех1/Проба системы v2 22.11/вслепую')
    dst.mkdir(parents=True, exist_ok=True)
    key = {}
    for slug in slugs:
        cands = [STUDIO / 'out' / f'{slug}.mp4', ARCHIVE / slug / 'out' / f'{slug}.mp4', ARCHIVE / slug / 'out' / slug / 'final.mp4']
        src = next((c for c in cands if c.is_file()), None)
        if not src:
            print('нет ролика:', slug)
            continue
        name = ''.join(random.choice(string.ascii_uppercase) for _ in range(3)) + '.mp4'
        shutil.copy2(src, dst / name)
        key[name] = slug
    stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
    kp = Path('/srv/video-factory/v2-eval') / f'blind-key-{stamp}.json'
    kp.parent.mkdir(parents=True, exist_ok=True)
    kp.write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{len(key)} роликов → {dst}; ключ (владельцу не показывать до оценки): {kp}')


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return
    opt = {a[i][2:]: a[i + 1] for i in range(len(a) - 1) if a[i].startswith('--') and not a[i + 1].startswith('--')}
    cmd = a[0]
    if cmd == 'make':
        make(a[1], a[2], v1='--v1' in a)
    elif cmd == 'run':
        run(a[1], opt.get('until', 'video'), opt.get('account'))
    elif cmd == 'launch':
        launch(a[1], opt.get('account'), opt.get('until', 'video'))
    elif cmd == 'report':
        report(a[1:])
    elif cmd == 'pick':
        set_job(a[1], studio_concept=a[2])
    elif cmd == 'retry-staging':
        retry_staging(a[1])
    elif cmd == 'blind':
        blind(a[1:])
    elif cmd == 'memory':
        memory(a[1:])
    else:
        print(__doc__)


if __name__ == '__main__':
    main()
