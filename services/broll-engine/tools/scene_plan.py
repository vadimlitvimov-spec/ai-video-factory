"""Pre-layout requirements; structural validation is not visual approval."""
import re
from pathlib import Path

REL = 'script/scene-plan.json'
REQUIREMENTS = {'identity', 'github_name', 'github_stars', 'before_after', 'cta', 'real_material'}


def enabled(ob, d):
    return ob.load(d/'job.json', {}).get('review_workflow', 0) >= 2 or (d/REL).is_file()


def validate(ob, d):
    plan = ob.load(d/REL, {})
    beats = {b['id']: b for b in ob.load(d/'script/script.json', {}).get('beats', [])}
    scenes = plan.get('scenes')
    if not isinstance(scenes, list) or not scenes or not beats:
        raise ob.Fail('До вёрстки нужен script/scene-plan.json: scenes, products, cta_scene; образец в ref/scene-plan.md')
    ids, marks = {}, set()
    for row in scenes:
        if not isinstance(row, dict):
            raise ob.Fail('scene-plan: каждая сцена — объект')
        sid = row.get('id', '')
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,40}', sid) or sid in ids:
            raise ob.Fail('scene-plan: повтор или неверный id сцены')
        chapter = row.get('chapter')
        if chapter not in beats:
            raise ob.Fail(f'{sid}: неизвестная глава')
        for key in ('anchor', 'meaning', 'identity', 'group'):
            if not isinstance(row.get(key), str) or not row[key].strip():
                raise ob.Fail(f'{sid}: заполни {key}')
        if ob.norm(row['anchor']) not in ob.norm(beats[chapter]['spoken_text']):
            raise ob.Fail(f'{sid}: anchor отсутствует в речи главы')
        req = row.get('requires')
        if not isinstance(req, list) or not req or not set(req) <= REQUIREMENTS:
            raise ob.Fail(f'{sid}: requires — непустой список из {sorted(REQUIREMENTS)}')
        assets = row.get('assets')
        if not isinstance(assets, list):
            raise ob.Fail(f'{sid}: assets — список путей, допустим пустой')
        for path in assets:
            if not isinstance(path, str) or not path.startswith('broll/assets/'):
                raise ob.Fail(f'{sid}: материал должен лежать в broll/assets/')
            ob.inside(d/'broll/assets', path[len('broll/assets/'):])
        if 'before_after' in req:
            state = row.get('states')
            if not isinstance(state, dict) or any(not isinstance(state.get(k), str) or not state[k].strip() for k in ('before', 'after')):
                raise ob.Fail(f'{sid}: нужны наблюдаемые states.before и states.after')
        events = row.get('events', [])
        if not isinstance(events, list):
            raise ob.Fail(f'{sid}: events — список меток речи')
        for event in events:
            if not isinstance(event, dict) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,40}', event.get('id', '')) or event['id'] in marks:
                raise ob.Fail(f'{sid}: неверная или повторная метка события')
            if not event.get('anchor') or ob.norm(event['anchor']) not in ob.norm(beats[chapter]['spoken_text']) or not event.get('result'):
                raise ob.Fail(f'{sid}: событию нужны anchor из речи и видимый result')
            marks.add(event['id'])
        ids[sid] = row
    if {r['chapter'] for r in scenes} != set(beats):
        raise ob.Fail('scene-plan: запланируй каждую главу сценария, включая CTA')
    products = plan.get('products')
    if not isinstance(products, list):
        raise ob.Fail('scene-plan: products — полный список названных продуктов, допустим пустой')
    for product in products:
        if not isinstance(product, dict) or not product.get('name') or product.get('chapter') not in beats:
            raise ob.Fail('scene-plan: продукту нужны name и chapter первого представления')
        if not isinstance(product.get('source'), str) or not product['source'].startswith('https://'):
            raise ob.Fail('scene-plan: продукту нужен первоисточник source')
        repo = product.get('repo')
        if repo:
            scene = ids.get(product.get('github_scene'), {})
            if not ob.REPO.fullmatch(repo) or scene.get('chapter') != product['chapter']:
                raise ob.Fail('GitHub должен быть запланирован в главе первого представления: '+product['name'])
            if not {'github_name', 'github_stars'} <= set(scene['requires']):
                raise ob.Fail(product['name']+': в одной существующей сцене запланируй owner/repo и Star')
            asset = product.get('github_asset', '')
            if asset not in scene['assets'] or not asset.startswith('broll/assets/github/') or not asset.endswith('.json'):
                raise ob.Fail(product['name']+': укажи github_asset в assets сцены')
    cta = ids.get(plan.get('cta_scene'), {})
    if cta.get('chapter') != list(beats)[-1] or 'cta' not in cta.get('requires', []):
        raise ob.Fail('scene-plan: cta_scene относится к последней главе и содержит requires: cta')
    return plan


def binding(ob, d, plan):
    # visual_idea/source_refs are legitimate planning inputs; source freshness affects material requirements.
    return ob.digest({'plan': plan, 'script': ob.sha(d/'script/script.json'),
                      'sources': ob.sha(d/'script/sources.md'), 'version': 1})


def prepare(ob, d):
    plan = validate(ob, d)
    record = {'binding': binding(ob, d, plan), 'scenes': len(plan['scenes']), 'validated_at': ob.now(),
              'kind': 'structural_plan_only', 'plan': plan}
    ob.dump(d/'reviews/scene-plan.json', record)
    return {'plan': str(d/REL), 'scenes': record['scenes'], 'binding': record['binding'],
            'next': 'План проверен структурно. Собери независимые материалы через obr assets, затем bootstrap. Это не визуальный PASS.'}


def require(ob, d, *, assets=False, timing=False, complete=False):
    if not enabled(ob, d):
        return None
    plan = validate(ob, d)
    if ob.load(d/'reviews/scene-plan.json', {}).get('binding') != binding(ob, d, plan):
        raise ob.Fail('План сцен изменился или не проверен: obr scene-plan <slug> до вёрстки/проверки')
    if assets:
        missing = sorted({p for row in plan['scenes'] for p in row['assets'] if not ob.inside(d, p).is_file()})
        if missing:
            raise ob.Fail('Сначала собери запланированные материалы через obr assets: '+', '.join(missing))
        for product in plan['products']:
            if product.get('repo') and ob.load(d/product['github_asset'], {}).get('repo', '').lower() != product['repo'].lower():
                raise ob.Fail('Снимок другого репозитория: '+product['name'])
    if timing:
        authored = ob.load(d/'broll/timing.json', {}).get('scenes', [])
        expected = {s['id']: s for s in plan['scenes']}
        actual = [s.get('id') for s in authored]
        if len(actual) != len(set(actual)) or not set(actual) <= set(expected) or (complete and set(actual) != set(expected)):
            raise ob.Fail('timing.json расходится с составом сцен: обнови план до добавления/удаления сцены')
        for n, row in enumerate(authored):
            if n and ob.norm(row.get('anchor', '')) != ob.norm(expected[row['id']]['anchor']):
                raise ob.Fail(row['id']+': начало сцены должно соответствовать anchor плана')
            wanted = {e['id']: ob.norm(e['anchor']) for e in expected[row['id']].get('events', [])}
            present = {e['id']: ob.norm(e.get('anchor', '')) for e in row.get('marks', [])}
            if any(present.get(k) != v for k, v in wanted.items()):
                raise ob.Fail(row['id']+': запланированные события отсутствуют или перенесены на другие слова')
    return plan


def context(ob, d):
    if not enabled(ob, d):
        return {}
    plan = require(ob, d)
    return {s['id']: s for s in plan['scenes']}


def review_binding(ob, d):
    plan = require(ob, d)
    return binding(ob, d, plan) if plan is not None else None


def gate_review(ob, d, review):
    if enabled(ob, d) and review.get('scene_plan_binding') != review_binding(ob, d):
        raise ob.Fail('Проверка относится к другому плану сцен: повтори самопроверку и независимого критика')
