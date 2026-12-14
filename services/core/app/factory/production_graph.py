"""Stage 8: explicit dependencies through actual encoded-media review."""
from . import VERSION

CRITIC_FOCUSES = {
    'critic_content': 'Script fidelity, spoken ASR, product names, demonstration order, CTA, omissions and invented results; '
                      'audio timing and integrity measurements, never claim human listening',
    'critic_visual': 'Encoded crop readability, donor-host removal, captions, full background and source context; '
                     'S as the main presentation, brief meaningful V/A accents without percentage quotas, and continuous avatar clock',
}


def production_workflow(planning, replay=None):
    # Review meaning and montage once, against the produced crops before speech.
    # The planning-only workflow retains its own editorial review.
    nodes = [dict(s, deps=[d for d in s['deps'] if d != 'editorial'])
             for s in planning if s['key'] != 'editorial']
    for node in nodes:
        if node['key'] == 'handoff':
            node['combined_prevoice_review'] = True
        if node['key'] == 'audit':
            node.update(source_clock_only=True, model=None, effort=None, resource='media')
        if node['key'] == 'direction':
            node['montage_protocol'] = 'interval-montage-v1'
    def add(key, kind, deps, focus='', model=None):
        nodes.append(dict(key=key, kind=kind, deps=deps, focus=focus, model=model,
                          effort='high' if model else None, resource='codex' if model else 'media',
                          version=VERSION, max_attempts=2 if model else 3))
    if replay:
        nodes = nodes[:1]
        add('seed', 'accepted_seed', ['acquire'])
        source = 'seed'
    else:
        add('crops', 'crop_plan', ['handoff', 'inspect'], 'Choose safe source crop rectangles per shot; preserve real product/action/result', 'gpt-6-astra')
        add('visuals', 'prepare_visuals', ['handoff', 'crops', 'inspect'])
        source = 'visuals'
    add('visual_review', 'visual_review', [source] + ([] if replay else ['audit', 'inspect']),
        'Review source fidelity, script, montage and actual cleaned samples together before speech', 'gpt-6-astra')
    add('prevoice', 'prevoice', [source, 'visual_review'])
    add('voice', 'voice', ['prevoice', source])
    add('alignment', 'alignment', ['voice', source])
    if not replay:nodes[-1]['prepare_timeline_while_avatar'] = True
    add('avatar', 'avatar', ['voice', 'prevoice', source])
    add('compose', 'compose', [source, 'voice', 'alignment', 'avatar', 'prevoice'])
    add('render', 'render', ['compose'])
    add('qa', 'encoded_qa', ['render', 'compose', 'voice', 'avatar', source])
    for key, focus in CRITIC_FOCUSES.items():
        add(key, 'encoded_critic', ['qa', 'compose', source], focus, 'gpt-5.6-terra')
    add('delivery', 'delivery', ['render', 'compose', 'qa'] + list(CRITIC_FOCUSES))
    if not replay:
        # The producer owns script, montage and actual scene preparation in one
        # saved session. Legacy keys remain deterministic compatibility outputs
        # for the fenced paid stages, visual revisions and historical manifests.
        for node in nodes:
            if node['key'] in {'script','direction','handoff','crops','visuals','visual_review'}:
                node['producer_protocol'] = 'chat-producer-v1'
            if node['key'] == 'script':
                node.update(deps=['acquire','inspect','audit'], model='gpt-6-astra', effort='high')
            if node['key'] in {'direction','crops','visual_review'}:
                node.update(resource='media', model=None, effort=None)
    return nodes
