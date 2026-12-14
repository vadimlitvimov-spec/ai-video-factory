"""Stage 7 prepares an honest production handoff, not a synthetic finished MP4."""
from . import VERSION
from .contracts import digest
import hashlib
from pathlib import Path


def code_revision():
    return digest({p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                   for p in sorted(Path(__file__).parent.iterdir()) if p.suffix in {'.py','.mjs'}})


def workflow():
    nodes = []
    def add(key, kind, deps=(), focus='', model=None, effort=None):
        nodes.append(dict(key=key, kind=kind, deps=list(deps), focus=focus,
                          model=model, effort=effort, resource='codex' if model else 'media',
                          version=VERSION, max_attempts=2 if model else 3))
    add('acquire', 'acquire')
    add('inspect', 'inspect', ['acquire'])
    add('audit', 'audit', ['inspect'], 'Source transcript, visual actions, layout, crop risks and exact order', 'gpt-5.6-terra', 'high')
    add('script', 'script', ['audit', 'inspect'],
        'One close Russian adaptation: faithful meaning, lively spoken clarity, every phrase matched to donor action/result, '
        'original order and useful specifics preserved, foreign CTA replaced with own_cta', 'gpt-6-astra', 'medium')
    add('direction', 'direction', ['script', 'audit', 'inspect'],
        'One feasible montage: S as the main presentation, brief meaningful V/A accents without a fixed cycle or percentage quota, '
        'readable donor details and results, complete presenter replacement and clean splits, '
        'original actions preserved in order and a continuous avatar clock', 'gpt-6-astra', 'high')
    add('editorial', 'editorial', ['script', 'direction', 'audit', 'inspect'],
        'Independent script and montage review against donor evidence: flag mistranslation, omissions, invented claims, '
        'wrong CTA, text/action mismatch, lost donor actions and unreadable crops. This is not encoded video QA.', 'gpt-6-astra', 'high')
    add('handoff', 'handoff', ['acquire', 'inspect', 'audit', 'script', 'direction', 'editorial'])
    return nodes


def snapshot(profile, payload=None):
    graph = workflow()
    production = profile.get('production', {}).get('enabled', False)
    if production:
        from .production_graph import production_workflow
        graph = production_workflow(graph, (payload or {}).get('accepted_replay'))
    repair_policy = dict(profile.get('repair_agent', {'enabled': False}))
    if repair_policy.get('enabled'):
        repair_policy['scope'] = 'failed_stage'
    return {'software_version': VERSION, 'executor_sha256': code_revision(), 'profile': profile, 'profile_sha256': digest(profile),
            'repair_policy': repair_policy,
            'graph': graph, 'graph_sha256': digest(graph), 'output_kind': 'checked_mp4' if production else 'production_plan',
            'next_stage': '8: source cleanup, acquired-visual editorial gate, voice, avatar, render, encoded QA',
            'final_video_ready': False, 'production_enabled': production}
