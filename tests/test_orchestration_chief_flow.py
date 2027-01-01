import atexit
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

CONF = Path(__file__).resolve().parents[1] / 'dot_config/agent-orchestration'
PKG = Path(__file__).resolve().parents[1] / 'dot_config/agent-packages/chief-of-agents'

FAKE_HC = '''#!/bin/sh
echo "$@" >> "$FAKE_LOG"
case "$1" in
  get) cat "$FAKE_GET" ;;
  send|label) echo '{}' ;;
  ls) echo '{"terminals":[]}' ;;
  *) exit 1 ;;
esac
'''


# The fixtures describe herdr-app on this host; on WSL the adapter expects a remote machine instead.
NOT_WSL_PY = "import platform\nplatform.release = lambda: '6.8.0-generic'\n"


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
        (root / 'py').mkdir(); (root / 'py/sitecustomize.py').write_text(NOT_WSL_PY)
        conf = root / '.config/agent-orchestration'; conf.mkdir(parents=True)
        shutil.copy(CONF / 'executable_current-app.sh', conf / 'current-app.sh')
        (root / '.config/agent-packages').symlink_to(PKG.parent)
        self.log = root / 'hc.log'
        get = root / 'get.json'
        get.write_text(json.dumps({'address': 't1', 'labels': labels or {}, 'name': 'planner-x-aaaaaa'}))
        tasks_dir = root / '.local/state/agent-orchestration/tasks'
        tasks_dir.mkdir(parents=True)
        for task in tasks: (tasks_dir / (task['id'] + '.json')).write_text(json.dumps(task))
        self.env = {'PATH': f'{root / "bin"}:{os.environ["PATH"]}', 'HOME': str(self.tmp), 'PYTHONPATH': str(root / 'py'),
                    'HC_TERMINAL_ID': 't1', 'FAKE_LOG': str(self.log), 'FAKE_GET': str(get)}

    def run(self, script, payload, **extra):
        env = {**self.env, **extra}
        return subprocess.run([sys.executable, '-B', str(PKG / script)], input=json.dumps(payload),
                              capture_output=True, text=True, env=env, timeout=30)

    def hc_calls(self):
        return self.log.read_text().splitlines() if self.log.exists() else []


def planner_task():
    return {'id': 'demo', 'phase': 'planning', 'cwd': '/tmp',
            'backend': {'chief': {'app': 'hc-herdr-app', 'address': 't0', 'space': 'sp', 'pane': 'pn'}, 'owner': 'own',
                        'sandbox': 'none', 'places': {'hc-herdr-app': {'space': 'sp', 'tab': 'tb'}}},
            'workers': [{'name': 'planner-x-aaaaaa', 'role': 'planner', 'progress': 'assigned',
                         'backend': {'app': 'hc-herdr-app', 'address': 't1'}}]}


PLANNER_LABELS = {'orchestration.role': 'planner', 'orchestration.task': 'demo', 'orchestration.owner': 'own'}


class IdentityGuardTests(unittest.TestCase):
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
        self.assertTrue(any(c.startswith('send --json t0 demo / planner / complete / notification ') for c in env.hc_calls()))
        ledger = json.loads((env.tmp / '.local/state/agent-orchestration/tasks/demo.json').read_text())
        self.assertEqual(ledger['notifications'][0]['message'], 'plan: /p/plan.md')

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
        chief = planner_task(); chief['backend']['chief']['address'] = 't1'
        env = Env(tasks=[chief])
        self.assertEqual(env.run('hooks/chief_start.py', payload, AGENT_ORCH_CHIEF='1').stdout, '')
        self.assertEqual(env.hc_calls(), [])

    def test_deployed_hook_enrolls_the_launch_directory(self):
        env = Env()
        hook = env.tmp / '.claude/hooks/chief-of-agents/hooks/chief_start.py'
        hook.parent.mkdir(parents=True)
        shutil.copy(PKG / 'hooks/chief_start.py', hook)
        project, chief = env.tmp / 'project', env.tmp / 'chief'
        project.mkdir(); chief.mkdir()
        (env.tmp / 'bin/herdr-app').write_text(FAKE_APP.replace(
            '"tabs":[]', '"tabs":[{"id":"tb","terminals":[{"pane":"pn","terminal":"t1"}]}]'))
        sandbox = env.tmp / '.config/agent-orchestration/bin/agent-sandbox'
        sandbox.parent.mkdir()
        sandbox.write_text('#!/bin/sh\n'); sandbox.chmod(0o755)
        relay = env.tmp / '.local/state/agent-orchestration/relay.pid'
        self.addCleanup(lambda: relay.unlink(missing_ok=True))  # the relay exits without its pid file
        payload = {'hook_event_name': 'UserPromptSubmit', 'prompt': 'build a thing', 'cwd': str(chief)}
        subprocess.run([sys.executable, '-B', str(hook)], input=json.dumps(payload), capture_output=True, text=True,
                       env={**env.env, 'AGENT_ORCH_CHIEF': '1', 'AGENT_ORCH_CHIEF_PROFILE': 'hardened',
                            'AGENT_ORCH_PROJECT_CWD': str(project)}, timeout=30)
        ledgers = list((env.tmp / '.local/state/agent-orchestration/tasks').glob('*.json'))
        self.assertEqual([Path(json.loads(p.read_text())['cwd']).resolve() for p in ledgers], [project.resolve()])


FAKE_REX = '''#!/bin/sh
echo '{"block": {"window_id": "window:1"}}'
'''


class HandoverTests(unittest.TestCase):
    def test_a_resumed_session_takes_its_tasks_over_in_the_other_app(self):
        task = planner_task(); task['backend']['chief']['session'] = 'the-session'
        env = Env(tasks=[task])
        (env.tmp / 'bin/rex').write_text(FAKE_REX); (env.tmp / 'bin/rex').chmod(0o755)
        del env.env['HC_TERMINAL_ID']
        here = dict(REX_BLOCK='block:1', AGENT_ORCH_CHIEF='1', AGENT_ORCH_CHIEF_PROFILE='hardened', CLAUDECODE='1')
        payload = {'hook_event_name': 'UserPromptSubmit', 'prompt': 'go on', 'cwd': '/tmp', 'session_id': 'the-session'}
        out = json.loads(env.run('hooks/chief_start.py', payload, **here).stdout)['hookSpecificOutput']
        self.assertIn('you are its Chief here again', out['additionalContext'])
        tasks = env.tmp / '.local/state/agent-orchestration/tasks'
        self.assertEqual([p.name for p in tasks.glob('*.json')], ['demo.json'])
        chief = json.loads((tasks / 'demo.json').read_text())['backend']['chief']
        self.assertEqual((chief['app'], chief['address'], chief['session']), ('rex', 'block:1', 'the-session'))
        self.assertEqual(env.run('hooks/chief_start.py', payload, **here).stdout, '')


class CancelTests(unittest.TestCase):
    def cancel(self, env, text):
        return subprocess.run([sys.executable, '-B', str(PKG / 'scripts/orchestrate.py'), 'cancel', 'demo',
                               '--user-instruction', text], capture_output=True, text=True, env=env.env, timeout=30)

    def test_cancel_closes_a_task_without_verification_evidence(self):
        task = planner_task(); task['workers'] = []; task['backend']['chief']['address'] = 't1'
        env = Env(tasks=[task])
        self.assertNotEqual(self.cancel(env, ' ').returncode, 0)
        result = self.cancel(env, 'abort this task')
        self.assertEqual(result.returncode, 0, result.stderr)
        ledger = json.loads((env.tmp / '.local/state/agent-orchestration/tasks/demo.json').read_text())
        self.assertEqual((ledger['phase'], ledger['outcome']), ('closed', 'cancelled'))
        self.assertNotEqual(self.cancel(env, 'again').returncode, 0)


if __name__ == '__main__':
    unittest.main()
