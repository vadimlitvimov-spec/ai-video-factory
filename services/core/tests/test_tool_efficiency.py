import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agent_tools
import claude_run
import claude_usage
import library_help
import obr
import scene_edit


HTML = '''<style>shared
/* BEGIN CSS E01 */
.one{color:red}
/* END CSS E01 */
/* BEGIN CSS E02 */.two{color:blue}/* END CSS E02 */</style>
<!-- BEGIN SCENES E01 -->
<div id="E01" class="clip" data-start="1" data-duration="2" data-track-index="1">old</div>
<!-- END SCENES E01 -->
<!-- BEGIN SCENES E02 --><div id="E02">neighbor</div><!-- END SCENES E02 -->
<script>const shared=1;
/* BEGIN CODE E01 */
{const a=shared;}
/* END CODE E01 */
/* BEGIN CODE E02 */{const b=shared;}/* END CODE E02 */</script>'''


class Workspace(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.job = self.root / 'job'
        for d in ('broll/assets/crab-actions', 'review/crab', 'script', 'logs', 'agent'):
            (self.job / d).mkdir(parents=True, exist_ok=True)
        (self.job / 'job.json').write_text('{}')
        self.index = self.job / 'broll/index.html'
        self.index.write_text(HTML)
        self.tool = agent_tools.Tools('job', jobs=self.root, memory=self.root/'memory', roots=[])


class SceneEdits(Workspace):
    def test_owned_blocks_change_together_shared_and_neighbor_preserved(self):
        new_html = '<div id="E01" class="clip" data-start="1" data-duration="2" data-track-index="1">new</div>'
        with patch.object(self.tool, 'writable', return_value=self.index):
            self.tool.edit_scene('E01', css='.one{color:green}', html=new_html, code='{const a=2;}')
        result = self.index.read_text()
        self.assertIn('.one{color:green}', result)
        self.assertIn('>new</div>', result)
        self.assertIn('{const a=2;}', result)
        self.assertIn('const shared=1;', result)
        self.assertIn('/* BEGIN CSS E02 */.two{color:blue}/* END CSS E02 */', result)
        self.assertEqual(result.count('BEGIN'), HTML.count('BEGIN'))

    def test_one_invalid_block_makes_entire_request_atomic(self):
        with patch.object(self.tool, 'writable', return_value=self.index):
            with self.assertRaises(agent_tools.Refused):
                self.tool.edit_scene('E01', css='valid{}', html='<div id="E01" data-start="9">bad</div>')
        self.assertEqual(self.index.read_text(), HTML)

    def test_missing_repeated_markers_and_injected_markers_are_refused(self):
        for source, value in [(HTML.replace('/* END CSS E01 */', ''), 'a{}'),
                              (HTML+'/* BEGIN CSS E01 */', 'a{}'),
                              (HTML, '/* END CSS E02 */')]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                scene_edit.replace(source, 'E01', css=value)

    def test_preserves_timed_nodes_and_refuses_duplicate_id(self):
        original = '<div id="E01" data-start="1" data-duration="2" data-track-index="1">old</div>'
        for new in [original.replace('data-duration="2"', 'data-duration="3"'), original+original,
                    '<div id="new">wrong</div>']:
            with self.subTest(new=new), self.assertRaises(ValueError):
                scene_edit.replace(HTML, 'E01', html=new)

    def test_own_context_and_code_scope_are_required(self):
        context = self.job / 'review/scene-context.json'
        context.write_text('{"ids":["E02"]}')
        with self.assertRaises(ValueError):
            scene_edit.replace(HTML, 'E01', css='a{}', context=context)
        with self.assertRaises(ValueError):
            scene_edit.replace(HTML, 'E01', code='const a=2;')

    def test_resubmitting_current_blocks_is_byte_identical(self):
        text, changed = scene_edit.replace(HTML, 'E01', css='.one{color:red}', code='{const a=shared;}')
        self.assertEqual(text, HTML)
        self.assertEqual(changed, [])

    def test_scriptwriter_cannot_write_scene(self):
        self.tool.role = 'script'
        with self.assertRaises(agent_tools.Refused):
            self.tool.edit_scene('E01', css='a{}')
        self.assertEqual(self.index.read_text(), HTML)

    def test_malformed_old_batch_reports_error_without_mutation(self):
        with patch.object(self.tool, 'writable', return_value=self.index):
            for edits in ['[{"old_string":"x"}]', ['bad']]:
                result = agent_tools._handle(self.tool, {'id':1, 'method':'tools/call', 'params': {
                    'name':'edit_file','arguments':{'path':'broll/index.html','edits':edits}}})
                self.assertTrue(result['result']['isError'])
        self.assertEqual(self.index.read_text(), HTML)


class LibraryHelp(Workspace):
    def test_contract_and_card_retained_no_implementation_or_mutation(self):
        path = self.job / 'broll/assets/crab-actions/test.js'
        source = '/** opts: dur=4, >=2; finish hold|clear. */\n(function(){const o={};const dur=o.dur||4;\n' + 'INTERNAL_SVG_DATA'*1000 + '\n})();'
        path.write_text(source)
        (self.job/'review/crab/test.md').write_text('Use c.do(t, "test", {dur:4}); exact constraints')
        help_text = self.tool.library_help('broll/assets/crab-actions/test.js')
        self.assertIn('opts: dur=4, >=2; finish hold|clear.', help_text)
        self.assertIn('exact constraints', help_text)
        self.assertIn('dur: L2', help_text)
        self.assertNotIn('INTERNAL_SVG_DATA', help_text)
        self.assertEqual(path.read_text(), source)
        self.assertIn('INTERNAL_SVG_DATA', self.tool.read_file(str(path)))

    def test_existing_rig_documentation_available_and_unknown_params_not_invented(self):
        (self.job/'broll/assets/crab.js').write_text('window.Crab=function(){};')
        (self.job/'script/crab-rig.md').write_text('moveTo(t, x, y, dur, {gait}); x/y are top-left')
        help_text = self.tool.library_help('broll/assets/crab.js')
        self.assertIn('x/y are top-left', help_text)
        self.assertIn('read_file', help_text)

    def test_same_read_policy_and_only_order_library(self):
        (self.job/'script/not-a-library.js').write_text('private editorial file')
        for path in ['script/not-a-library.js', '../other/broll/assets/a.js', 'broll/assets/missing.js']:
            with self.subTest(path=path), self.assertRaises(agent_tools.Refused):
                self.tool.library_help(path)


class Commands(Workspace):
    def invoke(self, command, exit_code=0):
        args = argparse.Namespace(slug='job', dir='broll', args=command, timeout=90)
        with patch.object(obr, 'jobdir', return_value=self.job), patch.object(obr, 'media_env', return_value={}), \
                patch.object(obr, 'hf_version', return_value='0.9.0'), \
                patch.object(obr, 'run', return_value=(exit_code, 'diagnostic')) as run:
            result = obr.cmd_hf(args)
            return result, run.call_args, args.args

    def test_validate_normalizes_to_lint_without_extra_turn(self):
        result, call, original = self.invoke(['validate', '--verbose'])
        self.assertTrue(result['ok'])
        self.assertEqual(call.args[0][-2:], ['lint', '--verbose'])
        self.assertEqual(original, ['validate', '--verbose'])
        self.assertEqual(result['command'], 'lint')

    def test_help_is_supported(self):
        for flag in ('--help', '-h'):
            result, call, _ = self.invoke([flag])
            self.assertTrue(result['ok'])
            self.assertEqual(call.args[0][-1], flag)

    def test_strict_check_and_lint_failures_remain_failures(self):
        result, call, _ = self.invoke(['check', '--strict'], exit_code=1)
        self.assertFalse(result['ok'])
        self.assertEqual(call.args[0][-2:], ['check', '--strict'])
        result, _, _ = self.invoke(['validate'], exit_code=1)
        self.assertFalse(result['ok'])

    def test_render_and_paths_outside_order_remain_refused(self):
        for command in [['render'], ['validate', '-o', '../../outside.txt']]:
            with self.subTest(command=command), self.assertRaises(obr.Fail):
                self.invoke(command)


def result(primary=None, models=None, uuid='one'):
    return {'type':'result', 'uuid':uuid, 'subtype':'success', 'usage':primary or {}, 'modelUsage':models}


class Usage(Workspace):
    def test_primary_not_double_counted_and_auxiliary_models_included(self):
        event = result({'input_tokens':10,'output_tokens':20}, {
            'sonnet':{'inputTokens':10,'outputTokens':20},
            'haiku':{'inputTokens':30,'outputTokens':4,'thinkingTokens':2}})
        raw = claude_run.summarize([event])
        actual = claude_usage.reconcile(raw, {})
        summary = claude_run.summarize([event, {'type':'usage_accounting', **actual}])
        self.assertEqual(summary['tokens'], {'input':40,'cached_input':0,'output':24,'reasoning':2})
        self.assertEqual(summary['primary_tokens']['output'], 20)
        self.assertEqual(summary['auxiliary_tokens']['output'], 4)

    def test_cache_creation_and_reads_count_once(self):
        event = result({'input_tokens':2,'cache_creation_input_tokens':3,'cache_read_input_tokens':4,'output_tokens':5},
                       {'sonnet':{'inputTokens':2,'cacheCreationInputTokens':3,'cacheReadInputTokens':4,'outputTokens':5}})
        summary = claude_run.summarize([event])
        self.assertEqual(summary['tokens'], {'input':9,'cached_input':4,'output':5,'reasoning':0})
        self.assertEqual(summary['auxiliary_tokens'], claude_usage.zero())

    def test_legacy_partial_breakdown_and_duplicate_result(self):
        event = result({'input_tokens':10,'output_tokens':5}, {'sonnet':{'outputTokens':2}})
        summary = claude_run.summarize([event,event])
        self.assertEqual(summary['turns'], 1)
        self.assertEqual(summary['tokens']['output'], 5)
        self.assertTrue(claude_usage.reconcile(summary, {})['usage_notes'])
        old = claude_run.summarize([result({'input_tokens':7,'output_tokens':9})])
        self.assertEqual(old['tokens']['output'], 9)

    def test_assistant_stream_usage_not_added_to_final_usage(self):
        summary = claude_run.summarize([{'type':'assistant','message':{'usage':{'output_tokens':999},'content':[]}},
                                        result({'output_tokens':5})])
        self.assertEqual(summary['tokens']['output'], 5)

    def test_concurrent_nested_calls_and_idempotent_reprocessing(self):
        summary = claude_run.summarize([result({'input_tokens':10,'output_tokens':5},
                                             {'sonnet':{'inputTokens':10,'outputTokens':5}})])
        def record(i):
            return claude_usage.write_call(self.job, summary, account='bound', model='sonnet', effort='high',
                                          seconds=1, log=self.job/f'role-{i}.jsonl', offset=0)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(record, range(8)))
        data = record(0)
        self.assertEqual(len(data['calls']), 8)
        self.assertEqual(data['tokens']['output'], 40)
        self.assertEqual(data['model_usage']['sonnet']['output'], 40)
        self.assertIn('not subscription', data['quota_note'])

    def test_resumed_cumulative_model_counter_counts_only_growth(self):
        baselines = {}
        first = result({'output_tokens':5}, {'sonnet':{'outputTokens':5},'haiku':{'outputTokens':2}})
        first['session_id'] = 'same-session'
        s1 = claude_run.summarize([first])
        r1 = claude_usage.reconcile(s1, baselines)
        resumed = result({'output_tokens':3}, {'sonnet':{'outputTokens':8},'haiku':{'outputTokens':2}}, uuid='two')
        resumed['session_id'] = 'same-session'
        s2 = claude_run.summarize([resumed])
        r2 = claude_usage.reconcile(s2, baselines, resumed=True)
        self.assertEqual(r1['tokens']['output'], 7)
        self.assertEqual(r2['tokens']['output'], 3)
        self.assertEqual(r2['auxiliary_tokens']['output'], 0)
        self.assertEqual(r2['model_usage_delta']['haiku']['output'], 0)
        missing = claude_usage.reconcile(s2, {}, resumed=True)
        self.assertEqual(missing['tokens']['output'], 3)
        self.assertTrue(missing['usage_notes'])

    def test_runtime_writes_ledger_and_emits_complete_accounting(self):
        event = result({'output_tokens':5}, {'sonnet':{'outputTokens':5},'haiku':{'outputTokens':2}})
        event['session_id'] = 'runtime-session'
        log = self.job/'agent/role.jsonl'
        def execute(command, **kwargs):
            claude_run._event(kwargs['stdout'], event)
            return 0
        with log.open('wb') as stream, patch.object(claude_run, '_run', side_effect=execute):
            claude_run.run(['claude','--model','sonnet','--effort','high'], stdout=stream,
                           env={'CLAUDE_RUNTIME_JOB':str(self.job),'CLAUDE_RUNTIME_ACCOUNT':'bound'})
        summary = claude_run.summarize([json.loads(line) for line in log.read_text().splitlines()])
        self.assertEqual(summary['tokens']['output'], 7)
        ledger = json.loads((self.job/'agent/claude-usage.json').read_text())
        self.assertEqual(ledger['tokens']['output'], 7)
        self.assertEqual(ledger['model_usage']['haiku']['output'], 2)

    def test_telemetry_failure_does_not_discard_result(self):
        event = result({'output_tokens':5})
        log = self.job/'agent/role.jsonl'
        def execute(command, **kwargs):
            claude_run._event(kwargs['stdout'], event)
            return 'creative result'
        with log.open('wb') as stream, patch.object(claude_run, '_run', side_effect=execute), \
                patch.object(claude_usage, 'write_call', side_effect=OSError('disk diagnostic')):
            returned = claude_run.run(['claude','--model','sonnet','--effort','high'], stdout=stream,
                           env={'CLAUDE_RUNTIME_JOB':str(self.job),'CLAUDE_RUNTIME_ACCOUNT':'bound'})
        self.assertEqual(returned, 'creative result')
        self.assertIn('usage_accounting_error', log.read_text())


if __name__ == '__main__':
    unittest.main()
