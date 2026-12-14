"""Evidence-bound review coverage and incremental producer self-checks (stdlib only)."""
import hashlib
import json
from pathlib import Path

POLICY = Path(__file__).resolve().parents[1] / 'agent' / 'ref' / 'review-contract.md'
CHECKS = ('meaning_state', 'timing', 'readability', 'titles_captions', 'source', 'continuity')
STATES = ('pass', 'issue', 'not_visible', 'not_applicable')
VISUAL_ROLES = ('prevoice', 'broll', 'visual')


def policy_hash():
    return hashlib.sha256(POLICY.read_bytes()).hexdigest()


def coverage_schema():
    return {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False,
        'required': ['scene', 'checks', 'evidence'], 'properties': {
            'scene': {'type': 'string'}, 'evidence': {'type': 'string'},
            'checks': {'type': 'object', 'additionalProperties': False, 'required': list(CHECKS),
                       'properties': {k: {'type': 'string', 'enum': list(STATES)} for k in CHECKS}}}}}


def validate_checks(row):
    checks = row.get('checks')
    if not isinstance(checks, dict) or set(checks) != set(CHECKS) or any(v not in STATES for v in checks.values()):
        raise ValueError('Нужны все шесть категорий проверки с допустимыми статусами')
    if not isinstance(row.get('evidence'), str) or not row['evidence'].strip():
        raise ValueError('Нужно конкретное наблюдение, а не пустая отметка проверки')


def validate_coverage(review, scenes):
    rows = review.get('coverage')
    if isinstance(rows, dict):
        rows = [dict(v, scene=k) for k, v in rows.items() if isinstance(v, dict)] if all(isinstance(v, dict) for v in rows.values()) else None
    if not isinstance(rows, list):
        raise ValueError('Критик не вернул coverage всех сцен')
    ids = [r.get('scene') for r in rows if isinstance(r, dict)]
    if len(ids) != len(rows) or len(ids) != len(set(ids)) or set(ids) != set(scenes):
        raise ValueError('Coverage не совпадает со сценами: пропущены, повторены или выдуманы сцены')
    by_id = {r['scene']: r for r in rows}
    issues = review.get('issues') or []
    for issue in issues:
        named = issue.get('scenes')
        if not isinstance(named, list) or not named or not set(named) <= set(scenes) or issue.get('check') not in CHECKS:
            raise ValueError('Замечание должно называть существующие scenes и категорию check')
        if any(by_id[s]['checks'].get(issue['check']) != 'issue' for s in named):
            raise ValueError('Замечание не отражено в coverage указанных сцен')
    limitations = list(review.get('limitations') or [])
    for row in rows:
        validate_checks(row)
        for key, state in row['checks'].items():
            if state == 'issue' and not any(row['scene'] in i.get('scenes', []) and i.get('check') == key for i in issues):
                raise ValueError(f"{row['scene']}: issue/{key} без объяснения и исправления")
            if state == 'not_visible':
                limitations.append(f"{row['scene']}/{key}: недостаточно материала; {row['evidence']}")
    review['limitations'] = list(dict.fromkeys(limitations))


def pair_entries(pairs):
    return [{'id': p['pair'], 'scene': p['scene'], 'files': [p['file']],
             'context': {k: p.get(k) for k in ('ours_t', 'scene', 'mode', 'spoken', 'donor_t')}} for p in pairs]


def plan(ob, d, media, entries):
    """Carry only checked identical evidence, including immediate neighbours and current rules."""
    old = ob.load(d / 'reviews' / f'self-check-{media}.json', {}).get('entries', {})
    diagnostics = ob.load(d / 'review' / 'page-checks.json', {}).get('checks', {}) if media == 'storyboard' else {}
    findings = []
    for role in VISUAL_ROLES:
        review = ob.load(d / 'reviews' / f'{role}.json', {})
        if review.get('decision') == 'REVISE':
            findings += [i for i in review.get('issues', []) if i.get('severity') in ('major', 'blocker')]
    import scene_plan
    requirements = scene_plan.context(ob, d)
    bases = [ob.digest({'context': e.get('context'), 'scene': e['scene'], 'requirements': requirements.get(e['scene']),
                        'files': [ob.sha(ob.inside(d, p)) for p in e['files']]}) for e in entries]
    groups = {}
    for e, material in zip(entries, bases):
        group = requirements.get(e['scene'], {}).get('group')
        if group:
            groups.setdefault(group, []).append(material)
    rows = []
    for n, entry in enumerate(entries):
        related = [i for i in findings if not i.get('scenes') or entry['scene'] in i['scenes']]
        intent = requirements.get(entry['scene'], {})
        fingerprint = ob.digest({'material': bases[n], 'neighbours': bases[max(0, n-1):n+2], 'rules': policy_hash(),
                                 'related_scenes': groups.get(intent.get('group'), []),
                                 'diagnostics': diagnostics, 'open_findings': related})
        previous = old.get(entry['id'], {})
        retained = previous.get('fingerprint') == fingerprint and previous.get('verdict') == 'pass'
        regression = bool(related or previous.get('regression_required') or previous.get('fingerprint') and previous['fingerprint'] != fingerprint)
        rows.append(dict(entry, fingerprint=fingerprint, state='retained' if retained else 'pending',
                         requirements=intent, regression_required=regression,
                         previous_observation=previous.get('evidence') if regression else None,
                         open_findings=related))
    result = {'media': media, 'rules': policy_hash(), 'entries': rows,
              'pending': [e['id'] for e in rows if e['state'] == 'pending'],
              'retained': [e['id'] for e in rows if e['state'] == 'retained']}
    ob.dump(d / 'review' / f'work-{media}.json', result)
    # This is a template only; no affirmative observations are generated by software.
    template = {'entries': [{'id': e['id'], 'fingerprint': e['fingerprint'], 'verdict': 'fix',
                            'checks': {k: 'not_visible' for k in CHECKS}, 'evidence': '',
                            **({'regression': {k: '' for k in ('meaning','visibility','timing')}} if e['regression_required'] else {})}
                           for e in rows if e['state'] == 'pending']}
    ob.dump(d / 'review' / f'observations-{media}-template.json', template)
    return result


def submit(ob, d, media, entries):
    current = plan(ob, d, media, entries)
    ids = {e['id']: e for e in current['entries']}
    accepted = ob.load(d / 'reviews' / f'self-check-{media}.json', {}).get('entries', {})
    # Keep stale observations as the before-change record until replaced; they never grant retained/pass.
    accepted = {k: v for k, v in accepted.items() if k in ids}
    incoming = ob.load(d / 'review' / f'observations-{media}.json', {}).get('entries', [])
    if not isinstance(incoming, list):
        raise ob.Fail('observations.entries должен быть списком')
    seen, errors = set(), []
    for row in incoming:
        key = row.get('id') if isinstance(row, dict) else None
        try:
            if key in seen or key not in ids:
                raise ValueError('Повтор или неизвестный id')
            seen.add(key)
            if row.get('fingerprint') != ids[key]['fingerprint']:
                # A previous submission may coexist with a new partial one; it grants nothing.
                continue
            validate_checks(row)
            if row.get('verdict') not in ('pass', 'fix'):
                raise ValueError('verdict: pass или fix')
            if row['verdict'] == 'pass' and ('issue' in row['checks'].values() or all(v in ('not_visible', 'not_applicable') for v in row['checks'].values())):
                raise ValueError('Нельзя принять неустранённый дефект или полностью непросмотренный материал')
            if ids[key]['regression_required'] and row['verdict'] == 'pass':
                regression = row.get('regression', {})
                if not isinstance(regression, dict) or any(not isinstance(regression.get(k), str) or not regression[k].strip()
                                                         for k in ('meaning','visibility','timing')):
                    raise ValueError('После правки нужны отдельные наблюдения regression: meaning, visibility, timing с кадром/временем')
            accepted[key] = {k: row[k] for k in ('fingerprint', 'verdict', 'checks', 'evidence')}
            accepted[key]['regression_required'] = ids[key]['regression_required'] and row['verdict'] != 'pass'
            if row.get('regression'):
                accepted[key]['regression'] = row['regression']
        except (KeyError, TypeError, ValueError) as e:
            errors.append(f'{key}: {e}')
    ob.dump(d / 'reviews' / f'self-check-{media}.json', {'entries': accepted})
    current = plan(ob, d, media, entries)
    if errors or current['pending']:
        raise ob.Fail('Самопроверка не завершена: ' + '; '.join(errors + current['pending']) +
                      f'. Заполни review/observations-{media}.json по актуальному шаблону; успешные записи сохранены.')
    lines = ['# Самопроверка: ' + media, '', 'Конкретные наблюдения сборщика; это не независимый PASS.', '']
    for row in current['entries']:
        observation = accepted[row['id']]
        lines.append(f"{row['id']} | {row['scene']} | {observation['evidence']} | " +
                     ', '.join(f'{k}={v}' for k, v in observation['checks'].items()))
        if observation.get('regression'):
            lines.append('Проверка после правки: '+json.dumps(observation['regression'], ensure_ascii=False))
    target = d / 'review' / ('self-check.md' if media == 'storyboard' else f'self-check-{media}.md')
    target.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return {'pending': [], 'checked': len(ids), 'next': 'Самопроверка завершена: запускай независимого критика без нового круга compare.'}


def require(ob, d, media, entries):
    current = plan(ob, d, media, entries)
    if current['pending']:
        raise ob.Fail(f"Есть непроверенные изменения: {', '.join(current['pending'])}. "
                      f'Смотри review/work-{media}.json, заполни observations-{media}.json и obr self-check --media {media}.')
    return current


def sample_times(timing, captions):
    """Two states per scene, both sides of word marks, and real caption overlap; no silent truncation."""
    result = {}
    for sid, scene in timing['scenes'].items():
        start, end = scene['start'], scene['end']
        # Keep the first/last sample out of the designed transition where possible.
        times = {start + min(.35, (end-start)*.25), end - min(.2, (end-start)*.2)}
        for t in timing.get('marks', {}).values():
            if start <= t < end:
                times.update((max(start, t-2/30), min(end-1/30, t+4/30)))
        overlaps = [c for c in captions if c['start'] < end and c['end'] > start]
        if overlaps:
            c = overlaps[len(overlaps)//2]
            times.add((max(start, c['start']) + min(end, c['end'])) / 2)
        result[sid] = sorted({max(round(start*30), min(round(end*30)-1, round(t*30)))/30 for t in times})
    return result
