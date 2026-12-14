import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import agent_tools
import claude_run
import lite
import obr
import preview_check
import scene_context


HTML = '''<html><head><style>
body{color:black}
/* BEGIN CSS E01 */
.E01-title{font-size:90px}
/* END CSS E01 */
/* BEGIN CSS E02 */
.E02-private{color:red}
/* END CSS E02 */
</style></head><body>
<!-- BEGIN SCENES E01 -->
<div id="E01">first</div>
<!-- END SCENES E01 -->
<!-- BEGIN SCENES E02 -->
<div id="E02">other-scene</div>
<!-- END SCENES E02 -->
<script>const shared=1;
/* BEGIN CODE E01 */
const one=shared;
/* END CODE E01 */
/* BEGIN CODE E02 */
const other=123;
/* END CODE E02 */
</script></body></html>'''


class Workspace(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.job = self.root / 'job'
        (self.job / 'broll').mkdir(parents=True)
        (self.job / 'review').mkdir()
        (self.job / 'logs').mkdir()
        self.index = self.job / 'broll/index.html'
        self.index.write_text(HTML)
        (self.job / 'job.json').write_text(json.dumps({'engine_profile': 'claude-light'}))


class ContextTests(Workspace):
    def test_context_keeps_complete_owned_code_and_shared_helpers(self):
        result = scene_context.view(HTML, ['E01'])
        self.assertIn('const one=shared;', result)
        self.assertIn('const shared=1;', result)
        self.assertIn('.E01-title{font-size:90px}', result)
        self.assertNotIn('other-scene', result)
        self.assertNotIn('const other=123', result)
        line = HTML.splitlines().index('const one=shared;') + 1
        self.assertIn(f'{line}\tconst one=shared;', result)

    def test_default_tool_read_is_current_and_full_file_still_available(self):
        original = self.index.read_bytes()
        scene_context.prepare(self.job, [{'id': 'E01', 'adapt': 'retain full visual detail'}], ['E01'])
        tool = agent_tools.Tools('job', jobs=self.root, memory=self.root / 'memory', roots=[])
        self.assertNotIn('other-scene', tool.read_file('broll/index.html'))
        self.assertIn('other-scene', tool.read_file('broll/index.html', limit=5000))
        self.assertEqual(self.index.read_bytes(), original)
        self.index.write_text(HTML.replace('const one=shared;', 'const updated=shared;'))
        self.assertIn('const updated=shared;', tool.read_file('broll/index.html'))

    def test_jobs_without_context_keep_full_read(self):
        tool = agent_tools.Tools('job', jobs=self.root, memory=self.root / 'memory', roots=[])
        self.assertIn('other-scene', tool.read_file('broll/index.html'))

    def test_corrupt_context_does_not_hide_source(self):
        (self.job / 'review/scene-context.json').write_text('{bad')
        tool = agent_tools.Tools('job', jobs=self.root, memory=self.root / 'memory', roots=[])
        self.assertIn('other-scene', tool.read_file('broll/index.html'))


class EffortTests(Workspace):
    def test_models_preserved_and_only_builder_default_reduced(self):
        self.assertEqual(claude_run.pick(self.job, 'builder')['effort'], 'medium')
        self.assertEqual(claude_run.pick(self.job, 'builder')['model'], 'claude-sonnet-5-5')
        self.assertEqual(claude_run.pick(self.job, 'director')['effort'], 'high')
        self.assertEqual(claude_run.pick(self.job, 'crab')['effort'], 'high')
        (self.job / 'job.json').write_text('{"engine_profile":"claude-strong"}')
        self.assertEqual(claude_run.pick(self.job, 'builder')['model'], 'claude-opus-5-5')
        self.assertEqual(claude_run.pick(self.job, 'builder')['effort'], 'medium')
        (self.job / 'job.json').write_text('{"engine_profile":"gpt"}')
        self.assertIsNone(claude_run.pick(self.job, 'builder'))

    def test_custom_and_3d_scenes_keep_high(self):
        for sample in ['donor', 'crabs']:
            self.assertEqual(scene_context.effort([{'sample': sample}], self.job), 'high')
        (self.job / 'review/samples').mkdir()
        (self.job / 'review/samples/191.html').write_text('const world = W3.stage();')
        self.assertEqual(scene_context.effort([{'sample': '191'}], self.job), 'high')
        self.assertEqual(scene_context.effort([{'sample': '08'}], self.job), 'medium')

    def test_failed_visual_check_resumes_same_session_at_high(self):
        with patch.object(lite, 'JOBS', self.root):
            run = lite.Run('job')
            run.log = Mock()
            run.threads['builder-E01'] = 'existing-session'
            run.measure = Mock(side_effect=[{'ok': False, 'problems': ['E01: unreadable text']},
                                            {'ok': True, 'problems': []}])
            run.agent = Mock()
            self.assertEqual(run.measured('builder-E01', 'scene_check.py', 'job', ['E01'], self.root, 'Fix'), [])
            self.assertEqual(run.agent.call_args.kwargs['effort'], 'high')
            self.assertEqual(run.agent.call_args.kwargs['thread'], 'existing-session')

    def test_success_needs_no_extra_model_call(self):
        with patch.object(lite, 'JOBS', self.root):
            run = lite.Run('job')
            run.log, run.agent = Mock(), Mock()
            run.measure = Mock(return_value={'ok': True, 'problems': []})
            run.measured('builder-E01', 'scene_check.py', 'job', ['E01'], self.root, 'Fix')
            run.agent.assert_not_called()

    def test_measurement_failure_is_not_silently_accepted(self):
        with patch.object(lite, 'JOBS', self.root):
            run = lite.Run('job')
            run.log, run.agent = Mock(), Mock()
            run.threads['builder-E01'] = 'existing-session'
            run.measure = Mock(side_effect=[{'ok': None, 'error': 'page script crashed'}, {'ok': True}])
            run.measured('builder-E01', 'scene_check.py', 'job', ['E01'], self.root, 'Fix')
            self.assertIn('diagnose', run.agent.call_args.args[1])
            self.assertEqual(run.agent.call_args.kwargs['effort'], 'high')


class PreviewTests(Workspace):
    def test_javascript_error_identifies_source_before_capture(self):
        self.index.write_text('<script>const missing = ;</script>')
        result = preview_check.check(self.job / 'broll')
        self.assertFalse(result['ok'])
        self.assertIn('index.html:строка 1', result['problems'][0])

    def test_missing_library_and_stylesheet_are_reported(self):
        self.index.write_text('<script src="assets/missing.js"></script><link href="missing.css">')
        result = preview_check.check(self.job / 'broll')
        self.assertFalse(result['ok'])
        self.assertEqual(len(result['problems']), 2)

    def test_cache_invalidates_after_javascript_fix(self):
        cache = self.job / 'logs/preflight.json'
        self.index.write_text('<script>const missing = ;</script>')
        self.assertFalse(preview_check.check(self.job / 'broll', cache)['ok'])
        self.index.write_text('<script>const valid = 1;</script>')
        self.assertTrue(preview_check.check(self.job / 'broll', cache)['ok'])
        self.assertTrue(preview_check.check(self.job / 'broll', cache)['reused'])

    def test_cache_invalidates_after_stylesheet_appears(self):
        cache = self.job / 'logs/preflight.json'
        self.index.write_text('<link href="missing.css"><script>const valid=1;</script>')
        self.assertFalse(preview_check.check(self.job / 'broll', cache)['ok'])
        (self.job / 'broll/missing.css').write_text('body{}')
        self.assertTrue(preview_check.check(self.job / 'broll', cache)['ok'])

    def test_module_and_json_are_handled_correctly(self):
        self.index.write_text('<script type="module">await Promise.resolve();</script>'
                              '<script type="application/json">{"not":"JavaScript"}</script>')
        self.assertTrue(preview_check.check(self.job / 'broll')['ok'])

    def test_bad_script_prevents_hyperframes_capture(self):
        self.index.write_text('<script>throw new;</script>')
        args = argparse.Namespace(slug='job', dir='broll', args=['snapshot'], timeout=60)
        with patch.object(obr, 'jobdir', return_value=self.job), patch.object(obr, 'run') as capture:
            result = obr.cmd_hf(args)
        self.assertFalse(result['ok'])
        self.assertEqual(result['phase'], 'javascript-preflight')
        capture.assert_not_called()

    def test_third_preview_runs_diagnostics_without_capping_good_previews(self):
        args = argparse.Namespace(slug='job', dir='broll', args=['snapshot'], timeout=60)
        process = Mock(stdout='{"ok":true,"runtime":{"ok":true}}')
        with patch.object(obr, 'jobdir', return_value=self.job), \
             patch.object(preview_check, 'check', return_value={'ok': True}), \
             patch.object(obr, 'hf_version', return_value='0.8.61'), \
             patch.object(obr, 'run', return_value=(0, 'frames saved')) as capture, \
             patch.object(obr.subprocess, 'run', return_value=process) as diagnostic:
            for _ in range(3):
                self.assertTrue(obr.cmd_hf(args)['ok'])
        self.assertEqual(capture.call_count, 3)
        diagnostic.assert_called_once()
        self.assertEqual(diagnostic.call_args.kwargs['env']['PLAYWRIGHT_BROWSERS_PATH'], obr.BROWSERS)

    def test_runtime_errors_stop_another_blind_capture(self):
        (self.job / 'logs/preview-attempts.json').write_text('{"attempts":2}')
        args = argparse.Namespace(slug='job', dir='broll', args=['snapshot'], timeout=60)
        process = Mock(stdout='{"ok":false,"runtime":{"ok":false,"page_errors":["WIN is undefined"]}}')
        with patch.object(obr, 'jobdir', return_value=self.job), \
             patch.object(preview_check, 'check', return_value={'ok': True}), \
             patch.object(obr, 'run') as capture, \
             patch.object(obr.subprocess, 'run', return_value=process):
            result = obr.cmd_hf(args)
        self.assertFalse(result['ok'])
        self.assertIn('WIN is undefined', result['runtime']['page_errors'])
        capture.assert_not_called()


if __name__ == '__main__':
    unittest.main()
