#!/usr/bin/env python3
"""Self-checks for session.py: python3 test_session.py. Runs the hook with a fake HOME and fake herdr/hc on PATH."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HOOK = Path(__file__).resolve().parent / 'session.py'
CURRENT_APP = HOOK.parents[3] / 'agent-orchestration/executable_current-app.sh'
FAKE = '''#!/bin/sh
# Counts calls; fails until $FAIL_UNTIL calls have happened; $PANE is the pane_id returned.
n=$(cat "$HOME/count" 2>/dev/null || echo 0); n=$((n+1)); echo $n > "$HOME/count"
[ "$n" -le "${FAIL_UNTIL:-0}" ] && exit 1
echo "{\\"result\\": {\\"agent\\": {\\"pane_id\\": \\"${PANE:-p1}\\", \\"name\\": \\"a\\"}}}"
'''
FAKE_HC = '''#!/bin/sh
echo "$@" >> "$HOME/hc-calls"
echo '{"address": "t9", "labels": {}, "name": "a"}'
'''


class Hook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.bin = self.home / 'bin'; self.bin.mkdir()
        for name, body in (('herdr', FAKE), ('hc', FAKE_HC)):
            (self.bin / name).write_text(body); (self.bin / name).chmod(0o755)
        self.state = self.home / '.local/state/agent-orchestration'
        (self.state / 'tasks').mkdir(parents=True)
        self.log = self.state / 'hook.log'
        conf = self.home / '.config/agent-orchestration'; conf.mkdir(parents=True)
        shutil.copy(CURRENT_APP, conf / 'current-app.sh')

    def run_hook(self, event='SessionStart', env=None, payload=None):
        base = {'PATH': f'{self.bin}:{os.environ["PATH"]}', 'HOME': str(self.home), 'SECRET_TOKEN': 'hunter2'}
        base.update(env if env is not None else {'HERDR_ENV': '1', 'HERDR_PANE_ID': 'p1'})
        data = {'hook_event_name': event, 'source': 'startup', 'cwd': '/secret/cwd',
                'transcript_path': '/secret/transcript.jsonl'}
        data.update(payload or {})
        return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(data), capture_output=True, text=True,
                              env=base, timeout=20)

    def calls(self, name='count'):
        path = self.home / name
        return int(path.read_text()) if name == 'count' and path.exists() else (0 if name == 'count' else path.read_text())

    def last_log(self):
        return dict(kv.split('=', 1) for kv in self.log.read_text().splitlines()[-1].split(' '))

    def test_1_retry_succeeds_on_third_attempt(self):
        r = self.run_hook(env={'HERDR_ENV': '1', 'HERDR_PANE_ID': 'p1', 'FAIL_UNTIL': '2'})
        self.assertEqual(r.returncode, 0)
        self.assertIn('role: chief', json.loads(r.stdout)['hookSpecificOutput']['additionalContext'])
        self.assertEqual(self.calls(), 4)  # 3 lookups + the chief rename
        log = self.last_log()
        self.assertEqual((log['lookup'], log['attempt'], log['printed'], log['manual']), ('ok', '3', 'manual', 'yes'))

    def test_2_lookup_failure_prints_nothing_and_exits_zero(self):
        r = self.run_hook(env={'HERDR_ENV': '1', 'HERDR_PANE_ID': 'p1', 'FAIL_UNTIL': '99'})
        self.assertEqual((r.returncode, r.stdout), (0, ''))
        self.assertEqual(self.calls(), 3)
        log = self.last_log()
        self.assertEqual((log['lookup'], log['attempt'], log['reason'], log['printed']), ('failed', '3', 'exit', 'no'))

    def test_3_other_events_make_one_attempt_and_do_not_log(self):
        r = self.run_hook('UserPromptSubmit', env={'HERDR_ENV': '1', 'HERDR_PANE_ID': 'p1', 'FAIL_UNTIL': '99'})
        self.assertEqual((r.returncode, r.stdout), (0, ''))
        self.assertEqual(self.calls(), 1)
        self.assertFalse(self.log.exists())

    def test_4_record_for_another_pane_is_rejected(self):
        r = self.run_hook(env={'HERDR_ENV': '1', 'HERDR_PANE_ID': 'p1', 'PANE': 'pX'})
        self.assertEqual((r.returncode, r.stdout), (0, ''))
        self.assertEqual(self.calls(), 3)
        self.assertEqual((self.last_log()['lookup'], self.last_log()['reason']), ('failed', 'mismatch'))

    def test_5_bad_ledgers_are_skipped_not_fatal(self):
        tasks = self.state / 'tasks'
        (tasks / 'a-broken.json').write_text('{not json')
        (tasks / 'b-keys.json').write_text(json.dumps({'backend': {'chief': {'app': 'herdr-tui', 'address': 'p1'}}}))
        (tasks / 'c-good.json').write_text(json.dumps({'id': 't1', 'phase': 'planning', 'workers': [],
                                                       'backend': {'chief': {'app': 'herdr-tui', 'address': 'p1'}}}))
        r = self.run_hook()
        self.assertEqual(r.returncode, 0)
        self.assertIn('c-good.json', json.loads(r.stdout)['hookSpecificOutput']['additionalContext'])
        log = self.last_log()
        self.assertEqual((log['ledgers'], log['skipped'], log['printed'], log['role']), ('3', '2', 'enrolled', 'chief'))

    def test_6_log_is_fixed_keys_private_rotated_and_leaks_nothing(self):
        (self.state / 'tasks' / 'secret-ledger-name.json').write_text('{"id": "secret-ledger-id"}')
        self.run_hook(payload={'source': 'weird value'})
        text = self.log.read_text()
        for secret in ('hunter2', '/secret', 'secret-ledger', 'transcript'):
            self.assertNotIn(secret, text)
        self.assertEqual(stat.S_IMODE(self.log.stat().st_mode), 0o600)
        log = self.last_log()
        self.assertEqual(list(log), ['time', 'event', 'source', 'env', 'pane', 'lookup', 'attempt', 'reason',
                                     'role', 'manual', 'ledgers', 'skipped', 'printed', 'error', 'ms'])
        self.assertEqual((log['source'], log['env'], log['pane'], log['event']), ('other', 'herdr', 'p1', 'SessionStart'))
        self.log.write_text('x' * 100_001)
        self.run_hook()
        self.assertEqual((self.state / 'hook.log.1').stat().st_size, 100_001)
        self.assertLess(self.log.stat().st_size, 1000)

    def test_6b_invalid_pane_is_not_logged_verbatim(self):
        self.run_hook(env={'HERDR_ENV': '1', 'HERDR_PANE_ID': 'p1; rm -rf /', 'FAIL_UNTIL': '99'})
        self.assertEqual(self.last_log()['pane'], 'invalid')

    def test_7_ordinary_session_has_no_output_and_no_log(self):
        r = self.run_hook(env={})
        self.assertEqual((r.returncode, r.stdout), (0, ''))
        self.assertFalse(self.log.exists())
        self.assertEqual(self.calls(), 0)

    def test_8_hc_branch_does_not_use_herdr_and_logs_lookup_na(self):
        r = self.run_hook(env={'HC_TERMINAL_ID': 't9'})
        self.assertEqual(r.returncode, 0)
        self.assertEqual(self.calls(), 0)  # herdr never called
        self.assertEqual(self.calls('hc-calls').strip(), 'get --json t9')
        log = self.last_log()
        self.assertEqual((log['env'], log['lookup'], log['attempt'], log['printed']), ('hc', 'n/a', 'none', 'manual'))

    def test_8b_ordinary_rex_session_is_untouched_and_a_started_one_is_chief(self):
        r = self.run_hook(env={'REX_BLOCK': 'block:1'})
        self.assertEqual((r.returncode, r.stdout, self.log.exists()), (0, '', False))
        r = self.run_hook(env={'REX_BLOCK': 'block:1', 'AGENT_ORCH_CHIEF': '1', 'AGENT_ORCH_CHIEF_PROFILE': 'hardened'})
        context = json.loads(r.stdout)['hookSpecificOutput']['additionalContext']
        self.assertIn('role: chief. App: rex', context); self.assertIn('rex-orchestration', context)

    def test_8c_rex_worker_is_known_by_its_block_or_before_that_by_its_name(self):
        backend = {'app': 'rex'}
        task = {'id': 't1', 'phase': 'implementing', 'workers': [{'name': 'w', 'role': 'tester', 'backend': backend}],
                'backend': {'chief': {'app': 'rex', 'address': 'block:c'}}}
        for address, name, known in ((None, 'w', True), ('block:1', 'w', True), ('block:2', 'w', False), (None, '', False)):
            if address: backend['address'] = address
            else: backend.pop('address', None)
            (self.state / 'tasks/t1.json').write_text(json.dumps(task))
            r = self.run_hook(env={'REX_BLOCK': 'block:1', 'AGENT_ORCH_WORKER': name})
            self.assertEqual('role: tester' in r.stdout, known, (address, name))

    def test_9_slow_rename_is_nonfatal_and_uses_the_shared_deadline(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('session_under_test', HOOK)
        session = importlib.util.module_from_spec(spec); spec.loader.exec_module(session)
        seen = []

        def fake_run(argv, **kw):
            if argv[:3] == ['herdr', 'agent', 'get']:
                return subprocess.CompletedProcess(argv, 0, '{"result": {"agent": {"pane_id": "p1", "name": "a"}}}', '')
            if argv[0] == 'sh': return subprocess.CompletedProcess(argv, 0, 'herdr-tui p1\n', '')
            seen.append((argv[2], kw['timeout']))
            raise subprocess.TimeoutExpired(argv, kw['timeout'])
        info = {'started': session.time.monotonic() - 5, 'lookup': 'n/a', 'printed': 'no', 'ledgers': 0,
                'skipped': 0, 'manual': 'no', 'error': 'none'}
        env = {'HERDR_ENV': '1', 'HERDR_PANE_ID': 'p1', 'HOME': str(self.home), 'PATH': os.environ['PATH']}
        out = __import__('io').StringIO()
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(session.subprocess, 'run', fake_run), \
                mock.patch.object(session.sys, 'stdin', __import__('io').StringIO('{"hook_event_name": "SessionStart"}')), \
                mock.patch.object(session.sys, 'stdout', out):
            session.main(info)  # must not raise
        self.assertEqual(info['printed'], 'manual')
        self.assertIn('role: chief', out.getvalue())
        (verb, timeout), = seen
        self.assertEqual(verb, 'rename')
        self.assertTrue(1 <= timeout <= 3.01, timeout)  # 8 s deadline minus ~5 s already used

    def test_10_unexpected_exception_exits_zero_and_logs_class(self):
        # Force an unexpected exception class inside main().
        wrapper = self.home / 'run.py'
        wrapper.write_text(
            "import runpy, sys, subprocess\n"
            "import importlib.util\n"
            f"spec = importlib.util.spec_from_file_location('s', {str(HOOK)!r}); m = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(m)\n"
            "def boom(*a, **k): raise IndexError('x')\n"
            "m.lookup_agent = boom\n"
            "m.run(); sys.exit(0)\n")
        env = {'PATH': os.environ['PATH'], 'HOME': str(self.home), 'HERDR_ENV': '1', 'HERDR_PANE_ID': 'p1'}
        r = subprocess.run([sys.executable, str(wrapper)], input='{"hook_event_name": "SessionStart"}',
                           capture_output=True, text=True, env=env, timeout=20)
        self.assertEqual((r.returncode, r.stdout), (0, ''))
        self.assertEqual(self.last_log()['error'], 'IndexError')


if __name__ == '__main__':
    unittest.main()
