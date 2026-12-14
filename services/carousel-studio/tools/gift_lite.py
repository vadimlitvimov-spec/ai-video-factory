"""The gift agent (owner 2026-10-18: «может будет отдельный агент который собирает подарок?»).

After the writer and editor it rewrites notes/gift.md the Zhilnikov way — numbered items, the link in the name, a scene,
the install command word for word from the official page — and lists each command's source in notes/gift-sources.md.
gift_check then checks it; errors go back to the same thread once. The result: notes/gift-check.json.
Run as factory: python3 gift_lite.py <slug>. Stdlib only.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gift_check  # noqa: E402
from lite_agent import Agents  # noqa: E402

JOBS = gift_check.JOBS
ROLE = Path(__file__).resolve().parents[1] / 'agent-lite' / 'gift'


def run(slug, agents=None):
    """agents — lite.py's own (its log and its limit of parallel tasks); alone — a separate set under agent/gift."""
    job = JOBS / slug
    if agents is None:
        events = job / 'agent' / 'gift' / 'events.jsonl'
        events.parent.mkdir(parents=True, exist_ok=True)

        def log(stage, **data):
            with events.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps({'at': time.time(), 'stage': stage, **data}, ensure_ascii=False, default=str) + '\n')

        agents = Agents(job / 'agent' / 'gift', log, limit=2)
    start = time.time()
    _, thread = agents.run('gift', f'Заказ {slug}. Собери подарок по AGENTS.md: notes/gift.md и notes/gift-sources.md.',
                           role='gift', slug=slug, cwd=ROLE, timeout=1200)
    result, rounds = gift_check.check(job), 0
    if not result['ok']:
        rounds = 1
        agents.run('gift-fix', 'Проверка подарка нашла: ' + '; '.join(result['errors'][:12]) +
                   '. Исправь только это в notes/gift.md и notes/gift-sources.md.', role='gift', slug=slug, cwd=ROLE,
                   thread=thread, timeout=900)
        result = gift_check.check(job)
    result.update(seconds=round(time.time() - start), fix_rounds=rounds)
    (job / 'notes' / 'gift-check.json').write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    return result


if __name__ == '__main__':
    print(json.dumps(run(sys.argv[1]), ensure_ascii=False, indent=1))
