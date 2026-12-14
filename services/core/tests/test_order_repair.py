"""tools/order_repair.py — the repair of stopped orders (owner 2026-11-26). Run as factory:
PYTHONPATH=/opt/video-factory-own-broll/tools python3 -m unittest test_order_repair"""
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import order_repair as R


def line(**e):
    return json.dumps({'at': '2026-11-26T10:00:00+00:00', 'step': 'lite', **e}, ensure_ascii=False)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.patches = [mock.patch.object(R, name, root / sub) for name, sub in (
            ('JOBS', 'jobs'), ('STUDIO', 'studio'), ('SKILL', 'skill'), ('QUEUE', 'queue'), ('TRASH', 'trash'),
            ('HOME', 'home'), ('SNAP', 'home/snap'), ('STATE', 'home/state.json'), ('LOG', 'home/repair.log'),
            ('BUGS', 'home/bugs.md'), ('FAILOVER', 'home/failover.json'))]
        for p in self.patches:
            p.start()
        for sub in ('jobs', 'studio/episodes', 'studio/out', 'queue', 'trash', 'home/snap'):
            (root / sub).mkdir(parents=True, exist_ok=True)
        self.slug = 'net-20261127-miss-video-r1'
        self.d = R.JOBS / self.slug
        (self.d / 'agent').mkdir(parents=True)
        (self.d / 'job.json').write_text('{"studio_v2": true}')
        self.ids = mock.patch.object(R, 'factory_ids', return_value=(os.getuid(), os.getgid()))
        self.ids.start()
        self.busy = mock.patch.object(R, 'busy', return_value=False)
        self.busy.start()

    def tearDown(self):
        mock.patch.stopall()
        self.tmp.cleanup()

    def log(self, *lines):
        (self.d / 'log.jsonl').write_text('\n'.join(lines) + '\n', encoding='utf-8')

    def exit(self, **e):
        (self.d / 'agent' / 'last-exit.json').write_text(json.dumps(e, ensure_ascii=False))


class Reading(Base):
    def test_power_loss_is_a_reboot(self):
        self.log(line(stage='stage', name='graphics'))
        self.exit(exit=0, finished='2026-11-26T09:00:00Z')
        r = R.reading(self.d)
        boot = R.parse_ts('2026-11-26T10:05:00Z')
        self.assertEqual(R.classify(r, boot), 'reboot')
        self.assertEqual(R.classify(r, R.parse_ts('2026-11-26T09:30:00Z')), 'killed')

    def test_written_end_is_not_a_crash(self):
        self.log(line(stage='failed', error='студия v2 [failed, staging]: предпросмотр не прошёл'))
        self.exit(exit=1, error='студия v2 [failed, staging]: предпросмотр не прошёл', finished='2026-11-26T10:00:01Z')
        self.assertEqual(R.classify(R.reading(self.d), 2e9), 'agent')

    def test_background_lines_after_the_end_are_not_a_crash(self):
        # 25.11 net-20261126-creator-delta-video: the sources thread logged 4 min after «failed» and last-exit
        self.log(line(stage='stage', name='script'),
                 json.dumps({'at': '2026-11-25T22:17:38+00:00', 'step': 'lite', 'stage': 'failed', 'error': 'сценарий без PASS'}),
                 json.dumps({'at': '2026-11-25T22:21:23+00:00', 'step': 'lite', 'stage': 'first-source', 'name': 'fs-01'}))
        self.exit(exit=1, error='сценарий без PASS', finished='2026-11-25T22:17:38+00:00')
        self.assertEqual(R.classify(R.reading(self.d), 2e9), 'agent')

    def test_owner_stop_is_left_alone(self):
        self.log(line(stage='stage', name='graphics'))
        self.exit(exit=None, stopped_by='owner', finished='2026-11-26T10:01:00Z')
        self.assertIsNone(R.killed(R.reading(self.d), 2e9))
        self.assertEqual(R.blocked(self.d, self.slug), 'остановлен владельцем')

    def test_kinds(self):
        cases = {
            'студия v2 [held, text]: выбранный замысел говорит…': 'text',
            'студия v2 [held, concepts]: ждёт выбора замысла': 'owner-hold',
            'студия v2 [failed, versions]: правила в пакете не совпадают': 'deploy',
            'Остановлено до решения владельца о месте на диске': 'disk',
            "EACCES: permission denied, unlink '/x/.cache/webpack/0.pack'": 'perm',
            'студия v2 [failed, check]: проверка цеха не пройдена после исправлений': 'agent',
            'Квота закреплённого аккаунта ещё не восстановилась': 'account',
            'studio: API Error 529 overloaded': 'transient',
            'scout: Selected model is at capacity. Please try a different model.': 'transient',
            'scout: exceeded retry limit, last status: Too Many Requests': 'transient',
            'сценарий без PASS проверки сценария: ': 'agent',
            'Подарок не готов: агент подарка упал: gift: Selected model is at capacity.': 'gift',
            'Подарок не готов: агент подарка не успел за 40 мин ожидания. Телеграм вместо слова не озвучиваем': 'gift',
            # 06.12: кончились кредиты ElevenLabs — старый и новый текст остановки
            'voice: {"ok": false, "error": "Голосовой мост: результат требует разбора (provider_http_401). Повторно не заказывать; сообщить владельцу."}': 'voice-credits',
            'voice: {"ok": false, "error": "Голос: ElevenLabs отказал (provider_http_401) — кончились кредиты"}': 'voice-credits',
            'voice: {"ok": false, "error": "Голосовой мост: результат требует разбора (uncertain_provider_result)."}': 'agent',
        }
        for error, kind in cases.items():
            self.log(line(stage='failed', error=error))
            self.exit(exit=1, error=error, finished='2026-11-26T10:00:01Z')
            self.assertEqual(R.classify(R.reading(self.d), 2e9), kind, error)

    def delivery(self, speed=None, copy=False, review=True):
        dl = self.d / 'delivery'
        dl.mkdir(exist_ok=True)
        (dl / 'final.mp4').write_bytes(b'mp4')
        if review:
            (dl / 'review.json').write_text(json.dumps({'video_sha256': 'x', 'speed': speed}))
        if copy:
            (dl / 'final-x1.15.mp4').write_bytes(b'mp4')

    def test_copy_gap_after_a_crash(self):
        # 27.11 Лиза video-4: упал во время копии ×1,05, «Продолжить» увидел final.mp4 и сразу «done»
        self.log(line(stage='stage', name='finish'), line(stage='done', minutes=0.0))
        self.exit(exit=0, finished='2026-11-26T10:00:01Z')
        self.delivery()
        self.assertEqual(R.classify(R.reading(self.d), 2e9), 'copy')
        self.delivery(review=False)
        (self.d / 'delivery' / 'review.json').unlink()
        self.assertEqual(R.classify(R.reading(self.d), 2e9), 'copy')
        self.delivery(speed={'factor': 1.05, 'file': 'final-x1.15.mp4'}, copy=True)
        self.assertNotEqual(R.classify(R.reading(self.d), 2e9), 'copy')

    def test_crash_during_the_copy_is_still_a_reboot(self):
        self.log(line(stage='stage', name='finish'))
        self.exit(exit=0, finished='2026-11-26T09:00:00Z')
        self.delivery()
        self.assertEqual(R.classify(R.reading(self.d), R.parse_ts('2026-11-26T10:05:00Z')), 'reboot')

    def test_no_final_is_no_copy_gap(self):
        self.log(line(stage='failed', error='x'))
        self.exit(exit=1, error='x', finished='2026-11-26T10:00:01Z')
        self.assertFalse(R.reading(self.d)['gap'])

    def test_own_lines_do_not_make_a_new_failure(self):
        self.log(line(stage='failed', error='x'))
        self.exit(exit=1, error='x', finished='2026-11-26T10:00:01Z')
        before = R.reading(self.d)['mark']
        R.event(self.d, action='resume', kind='transient')
        with open(self.d / 'log.jsonl', 'a') as s:
            s.write(json.dumps({'at': 'z', 'step': 'account-failover', 'account_from': 'a'}) + '\n')
        self.assertEqual(R.reading(self.d)['mark'], before)
        self.assertNotIn('"stage"', (self.d / 'log.jsonl').read_text().splitlines()[-2])


class Aside(Base):
    def test_paths(self):
        ep = R.STUDIO / 'episodes' / self.slug
        (ep).mkdir(parents=True)
        (R.STUDIO / 'out' / self.slug / 'v2').mkdir(parents=True)
        ok = [ep / 'scenes-ch1.tsx', R.STUDIO / 'out' / self.slug / 'v2' / 'pixel-clip-5.json', self.d / 'broll' / 'x.json',
              R.STUDIO / 'out' / f'{self.slug}.review.json']
        bad = [self.d / 'voice' / 'narration.mp3', self.d / 'job.json', self.d / 'paid' / 'voice.json', self.d,
               R.STUDIO / 'episodes' / 'net-other' / 'spec.ts', ep / '..' / 'net-other' / 'spec.ts',
               R.STUDIO / 'out' / f'{self.slug}.mp4', R.STUDIO / 'episodes' / self.slug, Path('/etc/passwd')]
        for p in ok:
            self.assertIsNotNone(R.allowed_aside(self.slug, p), p)
        for p in bad:
            self.assertIsNone(R.allowed_aside(self.slug, p), p)

    def test_move(self):
        clip = R.STUDIO / 'out' / self.slug / 'v2' / 'pixel-clip-5.json'
        clip.parent.mkdir(parents=True)
        clip.write_text('{}')
        voice = self.d / 'voice' / 'narration.mp3'
        voice.parent.mkdir()
        voice.write_text('mp3')
        moved = R.move_aside(self.slug, [str(clip), str(voice)], 1)
        self.assertEqual(moved, [str(clip.resolve())])
        self.assertFalse(clip.exists())
        self.assertTrue(voice.exists())
        self.assertEqual(len(list((self.d / 'repair' / 'aside-1').glob('*pixel-clip-5.json'))), 1)

    def test_more_rounds_once_in_video(self):
        path = self.d / 'broll' / 'studio-v2.json'
        path.parent.mkdir()
        path.write_text(json.dumps({'phase': 'video', 'fixes': 4}))
        self.assertTrue(R.more_rounds(self.d))
        self.assertEqual(json.loads(path.read_text())['fixes'], R.FIX_ROUNDS - 1)
        path.write_text(json.dumps({'phase': 'preview', 'stagefix': 2}))
        self.assertFalse(R.more_rounds(self.d))


class Decisions(Base):
    def setUp(self):
        super().setUp()
        self.calls = []
        mock.patch.object(R, 'press_resume', side_effect=lambda c, d, why, fixed, kind, seen, state, quick:
                          self.calls.append(('resume', kind, quick)) or state.update({c['slug']: {**seen, 'quick': int(
                              seen.get('quick') or 0) + (1 if quick else 0), 'quick_error': c['reading']['error'][:300]}})
                          ).start()
        mock.patch.object(R, 'leave_owner', side_effect=lambda c, d, why, q, seen, state, kind:
                          self.calls.append(('owner', kind, why))).start()
        mock.patch.object(R, 'start_agent', side_effect=lambda c, d, r, kind, seen, state, conf:
                          self.calls.append(('agent', kind))).start()
        mock.patch.object(R, 'disk_free_gb', return_value=40.0).start()
        self.conf = dict(R.DEFAULTS)
        self.c = {'slug': self.slug, 'release': '20261127-miss-video', 'slot': time.time() + 6 * 3600, 'account': 'miss'}

    def run_kind(self, error, kind, state, seen=None):
        self.log(line(stage='failed', error=error))
        self.exit(exit=1, error=error, finished='2026-11-26T10:00:01Z')
        r = R.reading(self.d)
        R.handle(dict(self.c), self.d, r, kind, seen if seen is not None else state.get(self.slug, {}), state, self.conf)

    def test_quick_then_agent_on_the_same_error(self):
        state = {}
        self.run_kind('API Error 529 overloaded', 'transient', state)
        self.run_kind('API Error 529 overloaded', 'transient', state)
        self.assertEqual(self.calls, [('resume', 'transient', True), ('agent', 'agent')])

    def test_copy_quick_then_agent(self):
        state = {}
        self.run_kind('', 'copy', state)
        state[self.slug]['kind'] = 'copy'
        self.run_kind('', 'copy', state)
        self.assertEqual(self.calls, [('resume', 'copy', True), ('agent', 'agent')])

    def test_gift_quick_then_owner(self):
        # 01.12: Алиса 28.11 21:00 — подарок опоздал, концовку озвучили Телеграмом; теперь заказ встаёт и продолжается
        state = {}
        error = 'Подарок не готов: агент подарка не успел за 40 мин ожидания.'
        self.run_kind(error, 'gift', state)
        state[self.slug]['kind'] = 'gift'
        self.run_kind(error, 'gift', state)
        self.assertEqual([x[:2] for x in self.calls], [('resume', 'gift'), ('owner', 'gift')])

    def test_voice_credits_go_to_the_owner_without_the_agent(self):
        # 06.12 12:39: кончились кредиты ElevenLabs — агент не садится, владельцу «пополните и «Продолжить»»
        self.run_kind('voice: Голосовой мост (provider_http_401)', 'voice-credits', {})
        self.assertEqual([k[:2] for k in self.calls], [('owner', 'voice-credits')])
        self.assertIn('ElevenLabs', self.calls[0][2])

    def test_quick_cap(self):
        self.run_kind('x', 'reboot', {}, seen={'quick': 3})
        self.assertEqual(self.calls, [('agent', 'agent')])

    def test_text_hold(self):
        self.run_kind('студия v2 [held, text]: …', 'text', {})
        self.assertEqual(self.calls[0][:2], ('owner', 'text'))
        self.conf['text_hold'] = 'keep'
        with mock.patch.object(R, 'text_ok') as ok:
            self.run_kind('студия v2 [held, text]: …', 'text', {})
        ok.assert_called_once()
        self.assertEqual(self.calls[1], ('resume', 'text', True))

    def test_owner_holds_and_limits(self):
        self.run_kind('[held, concepts]', 'owner-hold', {})
        self.run_kind('x', 'agent', {}, seen={'agent': 2})
        self.c['slot'] = time.time() + 600
        self.run_kind('x', 'agent', {})
        self.assertEqual([k[:2] for k in self.calls], [('owner', 'owner-hold'), ('owner', 'agent'), ('owner', 'agent')])

    def test_day_cap_waits(self):
        state = {'_agent_runs': [time.time()] * 8}
        self.run_kind('x', 'agent', state)
        self.assertEqual(self.calls, [])

    def test_disk(self):
        with mock.patch.object(R, 'disk_free_gb', return_value=2.0):
            self.run_kind('месте на диске', 'disk', {})
        self.run_kind('месте на диске', 'disk', {})
        self.assertEqual([k[:2] for k in self.calls], [('owner', 'disk'), ('resume', 'disk')])

    def test_perm_without_root_files_goes_to_the_agent(self):
        with mock.patch.object(R, 'fix_owner', return_value=0):
            self.run_kind('EACCES', 'perm', {})
        with mock.patch.object(R, 'fix_owner', return_value=3):
            self.run_kind('EACCES', 'perm', {})
        self.assertEqual([k[:2] for k in self.calls], [('agent', 'agent'), ('resume', 'perm')])


class Follow(Base):
    def setUp(self):
        super().setUp()
        self.calls = []
        mock.patch.object(R, 'unit_active', return_value=False).start()
        mock.patch.object(R, 'press_resume', side_effect=lambda c, d, why, fixed, kind, seen, state, quick:
                          self.calls.append(('resume', why, fixed))).start()
        mock.patch.object(R, 'leave_owner', side_effect=lambda c, d, why, q, seen, state, kind:
                          self.calls.append(('owner', why, q))).start()
        (self.d / 'repair').mkdir()
        R.SNAP.mkdir(parents=True, exist_ok=True)
        (R.SNAP / f'{self.slug}.1.job.json').write_text('{"studio_v2": true}')
        self.seen = {'phase': 'agent', 'n': 1, 'agent': 1, 'unit': 'u', 'started': time.time(), 'mark': 'm',
                     'release': 'r', 'slot': time.time() + 9999}

    def verdict(self, **v):
        (self.d / 'repair' / 'verdict-1.json').write_text(json.dumps(v, ensure_ascii=False))
        (self.d / 'repair' / 'run-1.json').write_text(json.dumps({'exit': 0, 'turns': 12}))

    def test_resume_with_aside_and_job_guard(self):
        clip = R.STUDIO / 'out' / self.slug / 'v2' / 'pixel-clip-6.json'
        clip.parent.mkdir(parents=True)
        clip.write_text('{}')
        (self.d / 'job.json').write_text('{"studio_v2": true, "studio_text_ok": true}')
        self.verdict(decision='resume', cause='старые куски проверки', fixed=['spec.ts — рамка'], move_aside=[str(clip)])
        R.follow(self.slug, self.seen, {}, dict(R.DEFAULTS))
        self.assertEqual(self.calls[0][0], 'resume')
        self.assertIn('отодвинуто', self.calls[0][2])
        self.assertFalse(clip.exists())
        self.assertEqual(json.loads((self.d / 'job.json').read_text()), {'studio_v2': True})

    def test_owner(self):
        self.verdict(decision='owner', cause='замысел не ставится', owner_question='выбрать замысел B или C')
        R.follow(self.slug, self.seen, {}, dict(R.DEFAULTS))
        self.assertEqual(self.calls, [('owner', 'замысел не ставится', 'выбрать замысел B или C')])

    def test_agent_that_never_started_is_deferred(self):
        (self.d / 'repair' / 'run-1.json').write_text(json.dumps({'error': 'Claude отключён', 'turns': 0}))
        state = {}
        R.follow(self.slug, self.seen, state, dict(R.DEFAULTS))
        self.assertEqual(self.calls, [])
        self.assertEqual(state[self.slug]['agent'], 0)
        self.assertGreater(state[self.slug]['defer_until'], time.time())

    def test_stops_agent_when_owner_went_on(self):
        with mock.patch.object(R, 'unit_active', return_value=True), mock.patch.object(R, 'busy', return_value=True), \
                mock.patch.object(R.subprocess, 'run') as run:
            state = {}
            R.follow(self.slug, self.seen, state, dict(R.DEFAULTS))
        run.assert_called_once()
        self.assertEqual(state[self.slug]['verdict'], 'продолжен вручную')


class FinishCopy(unittest.TestCase):
    """27.11: a resumed order finishes the faster copy instead of taking final.mp4 for «done»."""

    def setUp(self):
        import obr
        import skill_broll
        import skill_heroine
        self.O, self.B, self.H = obr, skill_broll, skill_heroine
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name) / 'job'
        (self.d / 'delivery').mkdir(parents=True)
        (self.d / 'delivery' / 'final.mp4').write_bytes(b'mp4')
        self.lines, self.obr_calls = [], []
        run = mock.Mock()
        run.d, run.slug = self.d, 'net-20261127-creator-gamma-video-4'
        run.log.side_effect = lambda *a, **k: self.lines.append((a, k))
        run.obr.side_effect = lambda *a, **k: self.obr_calls.append(a)
        self.run = run

    def tearDown(self):
        self.tmp.cleanup()

    def review(self, **r):
        (self.d / 'delivery' / 'review.json').write_text(json.dumps(r))

    def test_heroine_makes_only_the_copy(self):
        self.review(video_sha256=self.O.sha(self.d / 'delivery' / 'final.mp4'), lead_frames=self.H.LEAD_FRAMES, speed=None)
        made = {'factor': self.H.SPEED, 'file': 'final-x1.15.mp4', 'sha256': 's'}
        with mock.patch.object(self.H, 'on', return_value=True), \
                mock.patch.object(self.O, 'speed_copy', return_value=made) as copy, \
                mock.patch.object(self.H, 'deliver') as deliver:
            self.B.finish(self.run)
        copy.assert_called_once()
        self.assertEqual(copy.call_args.kwargs, {'factor': self.H.SPEED, 'name': 'final-x1.15.mp4'})
        deliver.assert_not_called()
        self.assertEqual(json.loads((self.d / 'delivery' / 'review.json').read_text())['speed'], made)
        self.assertEqual(self.lines[0], (('stage',), {'name': 'finish'}))

    def test_heroine_without_its_review_delivers_again(self):
        self.review(video_sha256='other', lead_frames=self.H.LEAD_FRAMES)
        with mock.patch.object(self.H, 'on', return_value=True), mock.patch.object(self.H, 'deliver') as deliver:
            self.B.finish(self.run)
        deliver.assert_called_once_with(self.run)

    def test_skill_redelivers_through_obr(self):
        self.review(video_sha256='x', speed=None)
        with mock.patch.object(self.H, 'on', return_value=False):
            self.B.finish(self.run)
        self.assertEqual(self.obr_calls, [('deliver', self.run.slug)])

    def test_whole_delivery_is_left_alone(self):
        self.review(video_sha256='x', speed={'factor': 1.15})
        (self.d / 'delivery' / 'final-x1.15.mp4').write_bytes(b'mp4')
        with mock.patch.object(self.H, 'on', return_value=True), mock.patch.object(self.O, 'speed_copy') as copy:
            self.B.finish(self.run)
        copy.assert_not_called()
        self.assertEqual((self.lines, self.obr_calls), ([], []))


class AgentFence(unittest.TestCase):
    def test_writes_only_inside_the_order(self):
        rules = R.allowed('net-20261127-miss-video-r1')
        writes = [r for r in rules if r.startswith(('Edit(', 'Write('))]
        self.assertTrue(writes)
        for r in writes:
            self.assertIn('net-20261127-miss-video-r1', r)
            self.assertNotIn('job.json', r)
            self.assertTrue(r.split('(', 1)[1].startswith('//'), r)
        self.assertFalse([r for r in rules if r.startswith('Bash(') and ('render' in r or 'check2' in r or 'cover' in r)])
        self.assertFalse([r for r in rules if r.startswith(('Bash(cat', 'Bash(curl', 'Bash(python', 'Bash(rm'))])


if __name__ == '__main__':
    unittest.main()
