import atexit
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

PKG = Path(__file__).resolve().parents[1] / 'dot_config/agent-packages/herdr-orchestration'
sys.path.insert(0, str((PKG / 'scripts/orchestrate.py').parent))
spec = importlib.util.spec_from_file_location('orchestrate_chief_flow', PKG / 'scripts/orchestrate.py')
orchestrate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(orchestrate)

FAKE_HC = '''#!/bin/sh
echo "$@" >> "$FAKE_LOG"
case "$1" in
  get) cat "$FAKE_GET" ;;
  send|label) echo '{}' ;;
  ls) echo '{"terminals":[]}' ;;
  *) exit 1 ;;
esac
'''


FAKE_APP = '''#!/bin/sh
case "$1" in
  status) echo '{"errors":[]}' ;;
  ls) echo '{"spaces":[{"id":"sp","tabs":[]}]}' ;;
  do) echo '{}' ;;
  *) exit 1 ;;
esac
'''


class Env:
    """Temporary HOME with a fake hc first on PATH."""
    def __init__(self, labels=None, tasks=()):
        self.tmp = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, self.tmp, ignore_errors=True)
        root = self.tmp
        (root / 'bin').mkdir()
        for name, text in (('hc', FAKE_HC), ('herdr-app', FAKE_APP)):
            (root / 'bin' / name).write_text(text); (root / 'bin' / name).chmod(0o755)
        self.log = root / 'hc.log'
        get = root / 'get.json'
        get.write_text(json.dumps({'address': 't1', 'labels': labels or {}, 'name': 'planner-x-aaaaaa'}))
        tasks_dir = root / '.local/state/agent-orchestration/tasks'
        tasks_dir.mkdir(parents=True)
        for task in tasks: (tasks_dir / (task['id'] + '.json')).write_text(json.dumps(task))
        self.env = {'PATH': f'{root / "bin"}:{os.environ["PATH"]}', 'HOME': str(self.tmp),
                    'HC_TERMINAL_ID': 't1', 'FAKE_LOG': str(self.log), 'FAKE_GET': str(get)}

    def run(self, script, payload, **extra):
        env = {**self.env, **extra}
        return subprocess.run([sys.executable, '-B', str(PKG / script)], input=json.dumps(payload),
                              capture_output=True, text=True, env=env, timeout=30)

    def hc_calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []


def planner_task():
    return {'id': 'demo', 'phase': 'planning', 'cwd': '/tmp',
            'backend': {'adapter': 'hc-herdr-app', 'chief': 't0', 'owner': 'own', 'space': 'sp', 'tab': 'tb'},
            'workers': [{'name': 'planner-x-aaaaaa', 'role': 'planner', 'backend': {'terminal': 't1'}}]}


PLANNER_LABELS = {'orchestration.role': 'planner', 'orchestration.task': 'demo', 'orchestration.owner': 'own'}


class IdentityGuardTests(unittest.TestCase):
    def test_self_id_rejects_codex_without_local_launcher(self):
        with mock.patch.dict(os.environ, {'HC_TERMINAL_ID': 't1', 'CODEX_THREAD_ID': 'th'}, clear=True):
            with self.assertRaises(ValueError): orchestrate.self_id()
        with mock.patch.dict(os.environ, {'HC_TERMINAL_ID': 't1', 'CODEX_THREAD_ID': 'th',
                                          'AGENT_ORCH_CODEX_LOCAL': '1'}, clear=True):
            self.assertEqual(orchestrate.self_id(), 't1')
        with mock.patch.dict(os.environ, {'HC_TERMINAL_ID': 't1'}, clear=True):
            self.assertEqual(orchestrate.self_id(), 't1')

    def test_session_hook_ignores_shared_codex_daemon_identity(self):
        env = Env()
        payload = {'hook_event_name': 'SessionStart'}
        env.run('hooks/session.py', payload, CODEX_THREAD_ID='th')
        self.assertEqual(env.hc_calls(), [])
        env.run('hooks/session.py', payload, CODEX_THREAD_ID='th', AGENT_ORCH_CODEX_LOCAL='1')
        self.assertTrue(env.hc_calls())


class PlannerHandoverTests(unittest.TestCase):
    def test_exit_plan_mode_is_pushed_to_chief_and_denied(self):
        env = Env(PLANNER_LABELS, [planner_task()])
        result = env.run('hooks/session.py', {'hook_event_name': 'PreToolUse', 'tool_name': 'ExitPlanMode',
                                               'tool_input': {'planFilePath': '/p/plan.md'}})
        out = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(out['permissionDecision'], 'deny')
        self.assertTrue(any(c.startswith('send --json t0 ') and '/p/plan.md' in c for c in env.hc_calls()))

    def test_other_tools_and_roles_are_untouched(self):
        env = Env(PLANNER_LABELS, [planner_task()])
        env.run('hooks/session.py', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash'})
        self.assertFalse(any(c.startswith('send') for c in env.hc_calls()))

    def test_session_title_only_for_claude(self):
        env = Env(PLANNER_LABELS, [planner_task()])
        payload = {'hook_event_name': 'UserPromptSubmit'}
        self.assertEqual(env.run('hooks/session.py', payload).stdout.strip(), '')
        out = json.loads(env.run('hooks/session.py', payload, CLAUDECODE='1').stdout)['hookSpecificOutput']
        self.assertEqual(out['sessionTitle'], 'planner-x-aaaaaa')


class ChiefStartTests(unittest.TestCase):
    def test_ordinary_and_enrolled_sessions_do_nothing(self):
        env = Env()
        payload = {'hook_event_name': 'UserPromptSubmit', 'prompt': 'build a thing', 'cwd': '/tmp'}
        self.assertEqual(env.run('hooks/chief_start.py', payload).stdout, '')
        self.assertEqual(env.hc_calls(), [])
        chief = planner_task(); chief['backend']['chief'] = 't1'
        env = Env(tasks=[chief])
        self.assertEqual(env.run('hooks/chief_start.py', payload, AGENT_ORCH_CHIEF='1').stdout, '')
        self.assertEqual(env.hc_calls(), [])

    def test_deployed_hook_enrolls_the_launch_directory(self):
        env = Env()
        hook = env.tmp / '.claude/hooks/herdr-orchestration/hooks/chief_start.py'
        hook.parent.mkdir(parents=True)
        shutil.copy(PKG / 'hooks/chief_start.py', hook)
        packages = env.tmp / '.config/agent-packages'
        packages.mkdir(parents=True)
        (packages / 'herdr-orchestration').symlink_to(PKG)
        project, chief = env.tmp / 'project', env.tmp / 'chief'
        project.mkdir(); chief.mkdir()
        (env.tmp / 'bin/herdr-app').write_text(FAKE_APP.replace(
            '"tabs":[]', '"tabs":[{"id":"tb","terminals":[{"pane":"pn","terminal":"t1"}]}]'))
        sandbox = env.tmp / '.config/agent-orchestration/bin/agent-sandbox'
        sandbox.parent.mkdir(parents=True)
        sandbox.write_text('#!/bin/sh\n'); sandbox.chmod(0o755)
        relay = env.tmp / '.local/state/agent-orchestration/relay.pid'
        self.addCleanup(lambda: relay.unlink(missing_ok=True))  # the relay exits without its pid file
        payload = {'hook_event_name': 'UserPromptSubmit', 'prompt': 'build a thing', 'cwd': str(chief)}
        subprocess.run([sys.executable, '-B', str(hook)], input=json.dumps(payload), capture_output=True, text=True,
                       env={**env.env, 'AGENT_ORCH_CHIEF': '1', 'AGENT_ORCH_CHIEF_PROFILE': 'hardened',
                            'AGENT_ORCH_PROJECT_CWD': str(project)}, timeout=30)
        ledgers = list((env.tmp / '.local/state/agent-orchestration/tasks').glob('*.json'))
        self.assertEqual([Path(json.loads(p.read_text())['cwd']).resolve() for p in ledgers], [project.resolve()])


class CancelTests(unittest.TestCase):
    def cancel(self, env, text):
        return subprocess.run([sys.executable, '-B', str(PKG / 'scripts/orchestrate.py'), 'cancel', 'demo',
                               '--user-instruction', text], capture_output=True, text=True, env=env.env, timeout=30)

    def test_cancel_closes_a_task_without_verification_evidence(self):
        task = planner_task(); task['workers'] = []; task['backend'].update(chief='t1', chief_pane='pn')
        env = Env(tasks=[task])
        self.assertNotEqual(self.cancel(env, ' ').returncode, 0)
        result = self.cancel(env, 'abort this task')
        self.assertEqual(result.returncode, 0, result.stderr)
        ledger = json.loads((env.tmp / '.local/state/agent-orchestration/tasks/demo.json').read_text())
        self.assertEqual((ledger['phase'], ledger['outcome']), ('closed', 'cancelled'))
        self.assertNotEqual(self.cancel(env, 'again').returncode, 0)


if __name__ == '__main__':
    unittest.main()
