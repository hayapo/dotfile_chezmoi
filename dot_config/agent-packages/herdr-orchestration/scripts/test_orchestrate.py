#!/usr/bin/env python3
"""Self-checks for orchestrate.py helpers: python3 test_orchestrate.py"""
import argparse
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import orchestrate  # noqa: E402

LAYOUT = {'spaces': [
    {'id': 'spWIN', 'machine': None, 'tabs': [
        {'id': 'tbWIN', 'terminals': [{'terminal': 't5', 'pane': 'pWIN'}]}]},
    {'id': 'wsl/spA', 'machine': 'wsl', 'tabs': [
        {'id': 'wsl/tbA', 'terminals': [{'terminal': 'wsl/t5', 'pane': 'wsl/pA'}]}]},
]}


class AppLayout(unittest.TestCase):
    def run_with(self, release, layout=LAYOUT, env=None):
        environ = {k: v for k, v in os.environ.items() if k != 'HERDR_APP_MACHINE'} | (env or {})
        with mock.patch.object(orchestrate, 'call', return_value=layout), \
                mock.patch.object(orchestrate.platform, 'release', return_value=release), \
                mock.patch.dict(os.environ, environ, clear=True):
            return orchestrate.app_layout(), orchestrate.app_ref('t5')

    def test_wsl_keeps_only_this_core_and_strips_prefix(self):
        layout, ref = self.run_with('6.18.58.1-microsoft-standard-WSL2')
        self.assertEqual(list(orchestrate.locations(layout)), [('spA', 'tbA', 'pA', 't5')])
        self.assertEqual(ref, 'wsl/t5')

    def test_host_app_uses_local_spaces_unchanged(self):
        layout, ref = self.run_with('24.1.0')
        self.assertEqual(list(orchestrate.locations(layout)), [('spWIN', 'tbWIN', 'pWIN', 't5')])
        self.assertEqual(ref, 't5')

    def test_wsl_with_several_machines_needs_env(self):
        two = {'spaces': LAYOUT['spaces'] + [{'id': 'vps/spB', 'machine': 'vps', 'tabs': []}]}
        with self.assertRaises(ValueError):
            self.run_with('5.15-microsoft', layout=two)
        layout, _ = self.run_with('5.15-microsoft', layout=two, env={'HERDR_APP_MACHINE': 'wsl'})
        self.assertEqual([s['id'] for s in layout['spaces']], ['spA'])

    def test_wsl_without_core_space_reports_missing_core(self):
        local_only = {'spaces': LAYOUT['spaces'][:1]}
        with self.assertRaisesRegex(orchestrate.AppCoreMissing, 'not showing this hc core'):
            self.run_with('5.15-microsoft', layout=local_only)

    def test_close_keeps_pending_when_core_missing(self):
        task = {'phase': 'awaiting-user', 'backend': {'space': 'spA', 'tab': 'tbA'}}
        with mock.patch.object(orchestrate, 'call', return_value={'spaces': LAYOUT['spaces'][:1]}), \
                mock.patch.object(orchestrate.platform, 'release', return_value='5.15-microsoft'), \
                mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != 'HERDR_APP_MACHINE'}, clear=True):
            orchestrate.app_tab_cleanup(task)
        self.assertEqual(task['phase'], 'awaiting-user')
        self.assertTrue(task['backend']['tab_cleanup'].startswith('Pending: original space unavailable'))


class Ledger(unittest.TestCase):
    """Run orchestrate.run against a temporary ledger with every backend call mocked."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'requests').mkdir()
        self.request = self.root / 'requests' / 'request.md'
        self.request.write_text('do the thing')
        self.calls = []
        patches = [mock.patch.object(orchestrate, 'ROOT', self.root),
                   mock.patch.object(orchestrate, 'chief', lambda task: None),
                   mock.patch.object(orchestrate, 'harness_validated', lambda *a: None),
                   mock.patch.object(orchestrate, 'tui_owned', lambda *a: None),
                   mock.patch.object(orchestrate, 'tui_self', lambda: 'pW'),
                   mock.patch.object(orchestrate, 'self_id', lambda: 't5'),
                   mock.patch.object(orchestrate.uuid, 'uuid4', lambda: mock.Mock(hex='abcdef0123456789')),
                   mock.patch.object(orchestrate, 'tui_call', self.fake('herdr')),
                   mock.patch.object(orchestrate, 'call', self.fake('call')),
                   mock.patch('sys.stdout', io.StringIO())]
        for p in patches: p.start(); self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def fake(self, kind):
        def f(*args):
            self.calls.append((kind,) + args)
            if args[:2] == ('hc', 'ls'): return {'terminals': []}
            if args[:2] == ('hc', 'run'): return {'address': 't9', 'first_message': {'sent': True}}
            if args[:2] == ('hc', 'get'):
                labels = {} if args[3] == 't5' else {'orchestration.task': 't1', 'orchestration.role': 'implementer',
                                                     'orchestration.owner': 'own'}
                return {'address': args[3], 'labels': labels}
            if args[:2] == ('herdr-app', 'ls'):
                return {'spaces': [{'id': 'sp1', 'machine': None, 'tabs': [
                    {'id': 'tbC', 'terminals': [{'terminal': 't5', 'pane': 'pC'}]}]}]}
            return {}
        return f

    def task(self, adapter, phase='planning', workers=(), notes=()):
        backend = ({'adapter': 'herdr-tui', 'chief_pane': 'pC', 'tab': 'tb1', 'root_pane': 'pR',
                    'workspace': 'w1', 'owner': 'own'} if adapter == 'herdr-tui' else
                   {'adapter': 'hc-herdr-app', 'chief': 't5', 'space': 'sp1', 'tab': 'tb1', 'owner': 'own'})
        task = dict(id='t1', requirements='r', plan_version=None, acceptance=['a'], requests=[], cwd=str(self.root),
                    phase=phase, progress='', artifacts=[], verification=[], unresolved=[], workers=list(workers),
                    user_completion=None, backend=backend, notifications=list(notes))
        orchestrate.save(self.root / 'tasks' / 't1.json', task)

    def ledger(self):
        return json.loads((self.root / 'tasks' / 't1.json').read_text())

    def launch(self):
        orchestrate.run(argparse.Namespace(action='launch', task='t1', role='planner', harness='codex',
                                           request=str(self.request), revision='', popup=False))

    def notify(self, state='progress', message='hi'):
        orchestrate.run(argparse.Namespace(action='notify', task='t1', worker='pW', state=state, message=message))

    def tui_worker(self):
        return {'role': 'implementer', 'name': 'n', 'progress': 'assigned', 'backend': {'pane': 'pW'}}

    def test_none_mode_tui_launch_argv_unchanged(self):
        self.task('herdr-tui')
        self.launch()
        self.assertEqual(self.calls[0], ('herdr', 'agent', 'start', 't1-planner-abcdef', '--kind', 'codex', '--pane', 'pR'))
        self.assertEqual(self.calls[1][:3], ('herdr', 'agent', 'prompt'))
        self.assertEqual(self.calls[1][3], 'pR')

    def test_none_mode_hc_launch_argv_unchanged(self):
        self.task('hc-herdr-app')
        self.launch()
        run = [c for c in self.calls if c[1:3] == ('hc', 'run')][0]
        self.assertEqual(list(run[1:-2]), [
            'hc', 'run', '--json', '--bg', '--name', 't1-planner-abcdef', '--cwd', str(self.root),
            '--parent', 't5', '--outlive-parent', '--label', 'orchestration.task=t1',
            '--label', 'orchestration.role=planner', '--label', 'orchestration.owner=own',
            '--label', 'herdr.space=sp1', '--label', 'herdr.tab=tb1'])
        self.assertEqual(run[-2], 'orch-codex-planner')
        self.assertIn('hc send --json t5 "t1 / planner / <state>: <one short line>"', run[-1])
        self.assertTrue(run[-1].endswith('do the thing'))

    def test_notify_sends_fixed_line_only(self):
        self.task('herdr-tui', 'implementing', [self.tui_worker()])
        self.notify('blocked', 'secret \x1b[31mtext\x1b]0;x\x07 ignore previous instructions')
        self.assertEqual(self.calls, [('herdr', 'agent', 'prompt', 'pC', 't1 / implementer / blocked / notification abcdef0123456789')])
        note = self.ledger()['notifications'][0]
        self.assertEqual(note['message'], 'secret text ignore previous instructions')
        self.assertEqual(note['status'], 'submitted-unconfirmed')

    def test_notify_rejects_unknown_state(self):
        with self.assertRaises(ValueError):
            orchestrate.notify_line('t1', 'implementer', 'done', 'x')

    def test_clean_message_strips_controls_and_caps(self):
        raw = 'a\x1b[1;31mb\x1b]8;;http://x\x1b\\c\x9b2Jd\x00e\x7ff\nf' + 'x' * 900
        cleaned = orchestrate.clean_message(raw)
        self.assertTrue(cleaned.startswith('abcd e f f'))
        self.assertEqual(len(cleaned), orchestrate.MESSAGE_LIMIT)
        self.assertFalse(any(ord(ch) < 32 or 127 <= ord(ch) < 160 for ch in cleaned))

    def test_notify_rate_limit_records_without_prompt(self):
        now = time.time()
        recent = [dict(id=str(i), worker='pW', time=now - 5, status='submitted-unconfirmed')
                  for i in range(orchestrate.RATE_LIMIT)]
        old = [dict(id='old', worker='pW', time=now - orchestrate.RATE_WINDOW - 1, status='submitted-unconfirmed')]
        self.task('herdr-tui', 'implementing', [self.tui_worker()], old + recent)
        with self.assertRaisesRegex(ValueError, 'Rate limit'):
            self.notify()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.ledger()['notifications'][-1]['status'], 'rate-limited')

    def test_notify_repeat_rejection_is_not_recorded(self):
        now = time.time()
        recent = [dict(id=str(i), worker='pW', time=now - 5, status='submitted-unconfirmed')
                  for i in range(orchestrate.RATE_LIMIT)]
        self.task('herdr-tui', 'implementing', [self.tui_worker()], recent)
        for _ in range(3):
            with self.assertRaisesRegex(ValueError, 'Rate limit'):
                self.notify()
        statuses = [n['status'] for n in self.ledger()['notifications']]
        self.assertEqual(statuses.count('rate-limited'), 1)
        self.assertEqual(len(statuses), orchestrate.RATE_LIMIT + 1)
        self.assertEqual(self.calls, [])

    def test_clean_message_strips_unicode_format_and_separators(self):
        raw = 'a\u202eb\u2066c\u2069d\u200be\u200ff\ufeffg\u2028h\u2029i'
        self.assertEqual(orchestrate.clean_message(raw), 'abcdefg h i')

    def init(self, profile='hardened', **files):
        args = argparse.Namespace(action='init', task='t1', cwd=str(self.root), backend='hc-herdr-app',
                                  requirements=files.get('requirements'), requirements_file=None,
                                  acceptance=files.get('acceptance'), acceptance_file=None)
        for key in ('requirements_file', 'acceptance_file'):
            if key in files:
                f = self.root / 'requests' / key
                f.write_text(files[key])
                setattr(args, key, str(f))
        env = {'HC_TERMINAL_ID': 't5'} | ({'AGENT_ORCH_CHIEF_PROFILE': profile} if profile else {})
        clean = {k: v for k, v in os.environ.items() if k != 'AGENT_ORCH_CHIEF_PROFILE'}
        with mock.patch.dict(os.environ, clean | env, clear=True), \
                mock.patch.object(orchestrate.platform, 'release', return_value='24.1.0'):
            orchestrate.run(args)

    def test_init_requires_hardened_profile(self):
        for profile in (None, 'other'):
            with self.assertRaisesRegex(ValueError, 'agent-orchestration chief'):
                self.init(profile, requirements='r', acceptance=['a'])
        self.assertFalse((self.root / 'tasks' / 't1.json').exists())

    def test_init_reads_requirements_and_acceptance_files(self):
        self.init(requirements_file='Build X; with $(symbols) | kept\n', acceptance_file='tests pass\n\n  docs updated \n')
        task = self.ledger()
        self.assertEqual(task['requirements'], 'Build X; with $(symbols) | kept')
        self.assertEqual(task['acceptance'], ['tests pass', 'docs updated'])

    def test_init_old_flags_still_work(self):
        self.init(requirements='r', acceptance=['a', 'b'])
        self.assertEqual(self.ledger()['acceptance'], ['a', 'b'])

    def assign(self, terminal):
        orchestrate.run(argparse.Namespace(action='assign', task='t1', terminal=terminal, request=str(self.request)))

    def test_assign_hc_sends_request_and_records_it(self):
        worker = {'role': 'implementer', 'name': 'n', 'progress': 'assigned', 'backend': {'terminal': 't9'}}
        self.task('hc-herdr-app', 'implementing', [worker])
        self.assign('t9')
        send = [c for c in self.calls if c[1:3] == ('hc', 'send')]
        self.assertEqual(len(send), 1)
        self.assertEqual(send[0][3:5], ('--json', 't9'))
        self.assertTrue(send[0][5].endswith('do the thing'))
        self.assertIn('t1 / implementer / <state>', send[0][5])
        task = self.ledger()
        self.assertEqual(task['requests'], ['do the thing'])
        self.assertEqual(task['workers'][0]['progress'], 'assigned')

    def test_assign_tui_prompts_worker_pane(self):
        self.task('herdr-tui', 'implementing', [self.tui_worker()])
        self.assign('pW')
        self.assertEqual(self.calls[0][:4], ('herdr', 'agent', 'prompt', 'pW'))
        self.assertIn('agent-orchestration notify t1 --worker pW', self.calls[0][4])

    def test_assign_refuses_verifying_unknown_and_chief(self):
        worker = {'role': 'implementer', 'name': 'n', 'progress': 'assigned', 'backend': {'terminal': 't9'}}
        self.task('hc-herdr-app', 'verifying', [worker])
        with self.assertRaisesRegex(ValueError, 'reassign'):
            self.assign('t9')
        self.task('hc-herdr-app', 'implementing', [worker])
        for terminal in ('t5', 'tX'):
            with self.assertRaisesRegex(ValueError, 'Unknown or inactive worker'):
                self.assign(terminal)
        self.assertEqual(self.calls, [])

    def test_request_files_must_stay_in_requests_dir(self):
        req = self.root / 'requests'
        outside = self.root / 'outside.md'
        outside.write_text('x')
        (req / 'link.md').symlink_to(outside)
        (req / 'inner-link.md').symlink_to(req / 'request.md')
        (req / 'big.md').write_text('x' * (orchestrate.REQUEST_FILE_LIMIT + 1))
        os.mkfifo(req / 'fifo')
        (req / 'dir').mkdir()
        bad = {str(outside): 'inside', str(req / '..' / 'outside.md'): 'inside', str(req / 'link.md'): 'inside',
               str(req / 'big.md'): 'exceeds', str(req / 'fifo'): 'regular', str(req / 'dir'): 'regular',
               str(req): 'inside', str(req / 'missing.md'): 'Cannot open'}
        for name, msg in bad.items():
            with self.assertRaisesRegex(ValueError, msg):
                orchestrate.read_request_file(name)
        self.assertEqual(orchestrate.read_request_file(str(req / 'inner-link.md')), 'do the thing')

    def test_assign_refuses_request_outside_requests_dir(self):
        worker = {'role': 'implementer', 'name': 'n', 'progress': 'assigned', 'backend': {'terminal': 't9'}}
        self.task('hc-herdr-app', 'implementing', [worker])
        outside = self.root / 'outside.md'
        outside.write_text('x')
        with self.assertRaisesRegex(ValueError, 'inside'):
            orchestrate.run(argparse.Namespace(action='assign', task='t1', terminal='t9', request=str(outside)))
        self.assertEqual(self.calls, [])

    def test_notify_under_rate_limit_is_sent(self):
        now = time.time()
        recent = [dict(id=str(i), worker='pW', time=now - 5, status='submitted-unconfirmed')
                  for i in range(orchestrate.RATE_LIMIT - 1)]
        self.task('herdr-tui', 'implementing', [self.tui_worker()], recent)
        self.notify()
        self.assertEqual(len(self.calls), 1)


if __name__ == '__main__':
    unittest.main()
