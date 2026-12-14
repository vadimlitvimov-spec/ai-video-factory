"""One prompt through the own-broll Claude engine (its sign-ins), run as factory by tg_channel.ask_claude for the
channel's battle (owner 2026-10-28: «Битва — агенты прогоняют сами»). No tools, no MCP; the answer goes to
<job>/answer.txt. The job is pinned to a signed-in account (the engine's rotation may pick one that needs a sign-in).
Usage: tg_channel_claude.py check | <job_dir> <model> <effort> (the prompt is <job_dir>/prompt.txt).
"""
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, '/opt/video-factory-own-broll/tools')

import claude_accounts  # noqa: E402
import claude_run  # noqa: E402
import codex_run  # noqa: E402


def signed():
    settings = claude_run.settings()
    return [a['name'] for a in claude_accounts.accounts(settings) if claude_accounts._token(a)]


# What a channel call leaves on an account at the least (% of the window): below it not even a text starts there.
TEXT_FLOOR = {'five_hour': 3.0, 'seven_day': 1.0}
KEEP_SECONDS = 30 * 60   # one post (or one radar run) keeps its account while it stays free
WAIT_SECONDS = 5 * 60    # every account busy with a video: wait this long, then give up (the post tries later)


def _left(row, now):
    """{'five_hour'|'seven_day': % left} of the windows that have not started over; {} when never seen near a limit."""
    out = {}
    for kind, window in ((row or {}).get('windows') or {}).items():
        if not isinstance(window, dict) or not claude_accounts._number(window.get('used')):
            continue
        if claude_accounts._number(window.get('resets_at')) and window['resets_at'] <= now:
            continue
        k = 'seven_day' if kind.startswith('seven_day') else ('five_hour' if kind == 'five_hour' else None)
        if k:
            out[k] = min(out.get(k, 100.0), max(0.0, 100.0 - window['used']))
    return out


def pick_account(job):
    """Owner 01.12: through the pool, and only an account with no video on it. First the leftovers — accounts that
    by the pool's rules (5-hour window ≥ 80 %, week ≥ 5 %) take no new video, yet hold enough for a text; then the free
    account with the most left (a post must not cost it the next video). A post or a radar run keeps its account
    while it stays free. Returns (name, why) or (None, why)."""
    settings = claude_run.settings()
    configured = [a for a in claude_accounts.accounts(settings) if claude_accounts._has_login(a)]
    key = job.name[:13] if re.match(r'\d{8}-\d{4}', job.name) else job.name.split('-')[0]
    keep_path = job.parent / 'account.json'
    deadline = time.time() + WAIT_SECONDS
    while True:
        now = time.time()
        busy = claude_accounts.videos_at_work(settings, claude_accounts.running_units())
        with claude_accounts._state(settings) as state:
            cooldowns = dict(state.get('cooldowns') or {})
        readings = claude_accounts.limit_readings(settings, configured, check=False)
        try:
            kept = json.loads(keep_path.read_text(encoding='utf-8')) if keep_path.is_file() else {}
        except ValueError:
            kept = {}
        rows, skipped = [], {}
        rules = claude_accounts.take_rules(settings)
        agy_rules = rules.get('agy') if isinstance(rules.get('agy'), dict) else {}
        for account in configured:
            name, row = account['name'], readings.get(account['name'])
            is_agy = claude_accounts.is_agy(account)
            plan = claude_accounts._plan(rules, account)
            parallel_ok = is_agy and claude_accounts._number(plan.get('parallel')) and plan['parallel'] == 0
            if busy.get(name) and not parallel_ok:
                skipped[name] = 'идёт ролик'
                continue
            if cooldowns.get(name, 0) > now:
                skipped[name] = 'ждёт сброса лимита'
                continue
            if isinstance(row, dict) and row.get('error') == 'verification_required':
                skipped[name] = 'требуется верификация'
                continue
            left = _left(row, now)
            low = [k for k, floor in TEXT_FLOOR.items() if left.get(k, 100.0) < floor]
            if low:
                skipped[name] = 'лимит на нуле'
                continue
            if busy.get(name) and parallel_ok and left.get('seven_day', 100.0) < 8.0:
                skipped[name] = 'идёт ролик (держим запас недели)'
                continue
            leftover = claude_accounts.refusal(settings, account, row, now) is not None
            size = plan['size'] if claude_accounts._number(plan.get('size')) and plan['size'] > 0 else 1
            week_min = (agy_rules['week_left_min'] if is_agy and claude_accounts._number(agy_rules.get('week_left_min'))
                        else rules['week_left_min'])
            week_out = left.get('seven_day', 100.0) < float(week_min) / size  # out of videos till the week resets
            rows.append((name, leftover, left.get('five_hour', 100.0), left.get('seven_day', 100.0),
                         bool(isinstance(row, dict) and row.get('error')), week_out))
        if rows:
            mine = (kept.get(key) or {}) if isinstance(kept.get(key), dict) else {}
            if mine.get('account') in [r[0] for r in rows] and now - float(mine.get('at') or 0) < KEEP_SECONDS:
                name, why = mine['account'], 'тот же пост — тот же аккаунт'
            else:
                # The 5-hour leftover burns at its reset anyway; the week is what later videos live on. So: an account
                # out of videos till the week resets first (free to spend), then 5-hour leftovers with the most week
                # left (never push a scarce week under the video minimum), then a free account with the most left;
                # one the pool could not read (no answer, 403) last.
                def rank(r):
                    _, leftover, five, week, error, week_out = r
                    group = 0 if week_out else (1 if leftover else 2)
                    return (error, group, -week, -five) if group == 1 else (error, group, -five, -week)
                rows.sort(key=rank)
                name, leftover, five, week, _, week_out = rows[0]
                kind = ('недельный лимит для роликов кончился' if week_out else
                        'остаток окна (новый ролик не возьмёт)' if leftover else 'свободен')
                why = f'{kind}: в окне 5 ч {five:.0f} %, в неделе {week:.0f} %'
            kept = {k: v for k, v in kept.items() if isinstance(v, dict) and now - float(v.get('at') or 0) < KEEP_SECONDS}
            kept[key] = {'account': name, 'at': kept.get(key, {}).get('at') if kept.get(key, {}).get('account') == name
                         else now}
            try:
                keep_path.write_text(json.dumps(kept), encoding='utf-8')
                (job / 'account-choice.json').write_text(json.dumps({'account': name, 'why': why, 'skipped': skipped},
                                                                    ensure_ascii=False), encoding='utf-8')
            except OSError:
                pass
            return name, why
        if time.time() >= deadline:
            return None, 'все аккаунты Claude заняты роликами или без лимита: ' + '; '.join(f'{k} — {v}' for k, v in skipped.items())
        time.sleep(30)


def main(job, model, effort):
    names = signed()
    if not names:
        print('Claude на сервере не залогинен (claude-login)')
        return 2
    job = Path(job)
    if not (job / 'job.json').is_file():
        (job / 'job.json').write_text(json.dumps({'slug': job.name, 'pipeline': 'channel'}), encoding='utf-8')
    job.mkdir(exist_ok=True)
    name, why = pick_account(job)
    if not name:
        print(why[:300])
        return 2
    claude_accounts.assignment(claude_run.settings(), job, existing_account=name)
    work = job / 'work'
    work.mkdir(exist_ok=True)
    opts = json.loads((job / 'opts.json').read_text(encoding='utf-8')) if (job / 'opts.json').is_file() else {}
    images = [job / n for n in opts.get('images') or []]
    prompt_text = (job / 'prompt.txt').read_text(encoding='utf-8')
    is_agy = claude_accounts.is_agy({'name': name})
    if is_agy:
        if opts.get('web'):
            prompt_text += ('\n\nЕсли нужен поиск или чтение страницы — используй search_web / read_url; '
                            'команды терминала и запись файлов запрещены.')
        else:
            img_note = ' Приложенные картинки открывай через read_file.' if images else ''
            prompt_text += (f'\n\nВсё нужное уже в этом сообщении.{img_note} '
                            'Команды, терминал, поиск в сети и запись файлов не нужны и запрещены — ответь сразу.')
    cmd = claude_run.command({'model': model, 'effort': effort}, work, web=bool(opts.get('web')))
    data = claude_run.stdin(prompt_text, images)
    env = claude_run.env(job)
    log = job / f'claude-{int(time.time())}.jsonl'
    with log.open('wb') as out, log.with_suffix('.stderr.log').open('wb') as err:
        code = claude_run.run(cmd, input=data, stdout=out, stderr=err, timeout=900, cwd=str(work), env=env,
                              start_new_session=True).returncode
    summary = claude_run.summarize(codex_run.read_events(log))
    if is_agy and not code and not summary['failed'] and not summary['messages']:
        retry_prompt = (prompt_text + '\n\nПрошлая попытка ушла в инструменты и осталась без ответа. '
                        'Без запрещённых инструментов: напиши ответ сразу.')
        log = job / f'claude-{int(time.time())}-retry.jsonl'
        with log.open('wb') as out, log.with_suffix('.stderr.log').open('wb') as err:
            code = claude_run.run(cmd, input=claude_run.stdin(retry_prompt, images), stdout=out, stderr=err,
                                  timeout=900, cwd=str(work), env=env, start_new_session=True).returncode
        summary = claude_run.summarize(codex_run.read_events(log))
    if code or summary['failed'] or not summary['messages']:
        print((summary['errors'] or [f'код {code}'])[-1][:300])
        return 1
    (job / 'answer.txt').write_text(summary['messages'][-1].strip(), encoding='utf-8')
    return 0


if __name__ == '__main__':
    if sys.argv[1:] == ['check']:
        sys.exit(0 if signed() else 2)
    sys.exit(main(*sys.argv[1:4]))
