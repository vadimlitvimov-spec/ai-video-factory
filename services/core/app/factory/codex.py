import json
import os
import time
from pathlib import Path

from .contracts import SCHEMAS, validate_result
from .files import atomic_json
from .process import run
from .prompts import build_prompt


# Codex 0.153.2: provider capability controls Responses transport. Keep the
# built-in OpenAI name/auth and its auth-derived endpoint, but skip WebSocket
# reconnects. These process-local overrides never modify account config.
HTTPS_CONFIG_ARGS = (
    '-c', 'model_provider="factory_https"',
    '-c', 'model_providers.factory_https={name="OpenAI",wire_api="responses",requires_openai_auth=true,supports_websockets=false}',
)


class RoleError(RuntimeError):
    def __init__(self, category, message):
        self.category = category
        super().__init__(message)


def failure_category(output, account_home):
    text = output.lower()
    # A final rejected request outranks incidental reconnect messages emitted
    # by the transport. It must never disable either account or be retried there.
    if 'invalid_json_schema' in text or 'invalid schema for response_format' in text:
        return 'configuration'
    if any(x in text for x in ['usage limit', 'quota exceeded', 'rate limit', 'usage_limit']):
        return 'quota'
    # An explicit user-session failure still requires login. A backend API-key
    # rejection during ChatGPT auth is different: retry through the existing
    # account cooldown, without discarding the user's saved session.
    login_failed = any(x in text for x in ['not logged in', 'refresh token', 'refresh_token', 'authentication failed'])
    if not login_failed and ('incorrect api key provided' in text or 'invalid_api_key' in text):
        try:
            auth = json.loads((Path(account_home) / 'auth.json').read_text())
            tokens = auth.get('tokens') or {}
            if (auth.get('auth_mode') == 'chatgpt' and not auth.get('OPENAI_API_KEY')
                    and tokens.get('access_token') and tokens.get('refresh_token')):
                return 'transient_account'
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        return 'auth'
    if login_failed or any(x in text for x in ['unauthorized', 'authentication']):
        return 'auth'
    if any(x in text for x in ['stream disconnected', 'connection closed', 'server error', '503']):
        return 'transient_account'
    return 'task'


def output_schema(model):
    schema = model.model_json_schema()
    def check(node, path='$'):
        if isinstance(node, dict):
            if node.get('type') == 'object':
                if set(node.get('required', [])) != set(node.get('properties', {})) or node.get('additionalProperties') is not False:
                    raise RoleError('configuration', 'Codex configuration: invalid_json_schema at '+path+'; every property must be required, use null for optional values')
            for key, value in node.items():check(value, path+'.'+key)
        elif isinstance(node, list):
            for index, value in enumerate(node):check(value, path+f'[{index}]')
    check(schema)
    return schema


TASKS = {
    'audit': '''CURRENT TASK: OBSERVE THE ORIGINAL DONOR ONLY. You are not writing our script or planning our edit.
Describe actual sampled donor frames, the visible product/action/result, original layout, original host/captions,
and what the donor actually says. donor_layout must describe the ORIGINAL source composition, even if it is
constant 50/50 throughout. Never label source layout using our desired alternating A/V/S plan.
Do not put proposed Russian lines, rewritten CTA, our avatar, or READY_FOR_PRODUCTION_REVIEW in observations.
Record visible product names verbatim where legible; distinguish ASR guesses from visible text.
Risks describe source extraction/crop legibility limits. Mark sampling uncertainty and incomplete actions.
Your summary is a source audit, not a proposed adaptation or editorial approval.''',
    'script': '''CURRENT TASK: create a close Russian spoken adaptation as ordered beats with real source ranges.
Preserve donor specifics and action order; keep names from visible evidence over phonetic ASR guesses.
Do not convert donor-only personal tests into our verified tests. Keep general product descriptions natural and direct.
Names, uncertainties, provenance and QA caveats belong in metadata, not repeated spoken disclaimers.
Replace only foreign promotional CTA with own_cta. Do not write an original unrelated narrative.
Output spoken text only inside spoken_text, no subtitle instructions or scene directions there.
For EVERY beat, visual_action must name the actual original product/action/result in its source interval,
using the source audit/transcript. This factual speech-to-source link is required, never an empty string.
Do not specify our A/V/S layouts, avatar placement or cleanup in visual_action; the director handles those.
For a hook/CTA over the original presenter, describe that original presenter shot honestly.
The last beat is closing CTA; every prior beat is the main body. source ranges refer to original video seconds.
Produce one finished adaptation for independent editorial review. Do not generate competing versions or synthesize alternatives.
Prepare pronunciations in this same response: one lowercase Latin word and one Cyrillic phonetic token (no spaces) for EACH distinct Latin word in spoken_text, including brands and letter abbreviations. Use pronunciations=[] if none. These are alignment metadata only: preserve original spoken_text and display names, do not claim heard pronunciation.''',
    'direction': '''CURRENT TASK: propose our edit using the supplied fixed script; do not rewrite its words.
Use every beat ID in exact order, with one or more shots per beat. A/V/S are OUR layouts, not the donor layouts.
Include all three layouts and >=3 changes before the final CTA beat. S is the main presentation with complete readable UI;
V briefly highlights a result/detail and A a spoken emphasis, then return to S. Use unequal shares, no quota or fixed loop.
Place avatar-only shots inside the middle of the content, not solely the opening/final product/CTA.
Do not mechanically assign one layout to each product; use justified changes within longer product beats.
Source interval of each shot must fit its beat. Preserve each action/result; avoid cutting readable labels/tooltips.
List practical donor-host/caption cleanup and crop constraints; do not claim they were already executed.
Keep a continuous avatar clock across returns. Produce one complete implementable plan for independent editorial review.''',
    'editorial': '''CURRENT TASK: independently review this production PLAN against source evidence.
Compare the Russian script with the donor transcript, source audit and actual sampled frames.
Find mistranslations, omitted useful specifics, invented claims, wrong product names, incorrect CTA replacement,
text/action mismatches, changed donor action order, missing beat coverage, unusable proposed crops and missing A/V/S
in the main body. S should carry the main presentation; flag long V/A passages lacking a concrete content/fit reason,
not sustained useful S explanations. Whole readable UI does not itself require V. Compare actual source audit with proposed direction. Review independently; the adapter's rationale
is not evidence that its wording is faithful. Request concrete corrections rather than writing competing scripts.
Do not approve merely because JSON validates. Distinguish blockers in the current plan from downstream checks
(cleanup, actual-voice timing, lip-sync, encoded QA) that necessarily remain for stage 8.
Use NEEDS_REVISION with concrete issues for current blockers; otherwise READY_FOR_PRODUCTION_REVIEW and issues=[].
Put future cleanup/audio/render checks in downstream_checks, not in issues. Unverified sampled details remain explicit.
No claims of listening, reviewing all frames, or approving a finished video.'''
}


def execute(claim, base, directory, inputs, cancel, schema_type=None, task=None):
    spec = claim['spec']
    schema = directory / 'schema.json'
    from .contracts import ScriptProposal
    provider_schema = schema_type or (ScriptProposal if spec['kind']=='script' else SCHEMAS[spec['kind']])
    compact = getattr(schema_type, '__name__', '') == 'FrameBatch'
    if compact:
        from .director_packets import CompactFrameBatch, COMPACT_TASK
        provider_schema = CompactFrameBatch
        task = (task or TASKS[spec['kind']]) + COMPACT_TASK
    atomic_json(schema, output_schema(provider_schema))
    final = directory / 'role.json'
    images = inputs['inspect'].get('contact_sheets', [])
    prompt, prompt_binding = build_prompt(claim, inputs, task or TASKS[spec['kind']], schema_type)
    # Prompt and structured result are reviewable; auth and raw process streams stay server-only.
    (directory / 'prompt.txt').write_text(prompt, encoding='utf-8')
    atomic_json(directory / 'prompt-binding.json', prompt_binding)
    disabled = ['shell_tool', 'unified_exec', 'apps', 'browser_use', 'computer_use',
                'image_generation', 'plugins', 'remote_plugin', 'hooks', 'multi_agent', 'skill_search']
    cmd = ['codex', 'exec', '--ignore-user-config', '--ignore-rules', '--ephemeral', '--skip-git-repo-check',
           '--sandbox', 'read-only', '--model', spec['model'], '-c', 'model_reasoning_effort="' + spec['effort'] + '"',
           '-c', 'web_search="disabled"', '--color', 'never', '--json', '--output-schema', str(schema),
           '--output-last-message', str(final)]
    cmd += HTTPS_CONFIG_ARGS
    for feature in disabled:
        cmd += ['--disable', feature]
    for ref in images:
        from .files import verified
        cmd += ['--image', str(verified(base, ref))]
    # --image accepts multiple values; end options so stdin's '-' is not another image.
    cmd += ['--', '-']
    env = {k: v for k, v in os.environ.items() if k in {'PATH', 'HOME', 'LANG', 'LC_ALL', 'TMPDIR', 'SSL_CERT_FILE', 'SSL_CERT_DIR'}}
    env['CODEX_HOME'] = claim['account_home']
    started = time.monotonic()
    code, out, err = run(cmd, directory, 720, cancel, stdin=prompt, env=env)
    elapsed = time.monotonic() - started
    events = []
    usage = {}
    for line in out.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get('type') in {'thread.started','turn.completed','turn.failed','error'}:
            events.append(event)
        if event.get('type') == 'turn.completed':
            usage = event.get('usage', {})
    atomic_json(directory / 'usage.json', {'usage': usage, 'model': spec['model'], 'effort': spec['effort'],
                                          'route': claim['route'], 'returncode': code,
                                          'elapsed_seconds': round(elapsed, 3), 'images': len(images),
                                          'wire_schema': provider_schema.__name__})
    if code or not final.is_file():
        category = failure_category(out + err, claim['account_home'])
        if category == 'configuration':
            raise RoleError(category, 'Codex configuration: invalid_json_schema; fix the response schema, account access is not the cause')
        raise RoleError(category, f'Codex {category}; exit={code}; inspect protected attempt logs')
    raw = json.loads(final.read_text())
    if compact:
        from .director_packets import expand
        raw = expand(raw, [f['id'] for f in inputs['frame_index']])
    data = schema_type.model_validate(raw).model_dump() if schema_type else validate_result(spec['kind'], raw, inputs['inspect']['duration'], inputs.get('script'))
    return {'kind': spec['kind'], 'result': data, 'independent_attempt': claim['token'],
            'image_bindings': images,
            'producer': {'model': spec['model'], 'effort': spec['effort'], 'route': claim['route']},
            'prompt_binding': prompt_binding}, dict(usage,model_seconds=round(elapsed,3),model_calls=1)
