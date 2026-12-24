#!/usr/bin/env python3
"""Start a plan-mode Chief task: enroll it and launch a Planner on the first prompt.

Runs only in a session started by `agent-orchestration chief` (AGENT_ORCH_CHIEF=1) that is
not already the Chief of an open task. Never retries: a half-done start is reported instead.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

ROOT = Path.home() / '.local/state/agent-orchestration'
SCRIPT = Path.home() / '.config/agent-packages/herdr-orchestration/scripts/orchestrate.py'


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=150)


def task_id(prompt):
    words = re.sub('[^a-z0-9]+', '-', prompt.lower()).strip('-')[:24].strip('-')
    return f'{words or time.strftime("task-%m%d")}-{uuid.uuid4().hex[:4]}'


def context(text, task=None):
    out = {'hookEventName': 'UserPromptSubmit', 'additionalContext': text}
    if task and os.environ.get('CLAUDECODE') == '1': out['sessionTitle'] = 'chief-' + task
    print(json.dumps({'hookSpecificOutput': out}))


def main():
    if os.environ.get('AGENT_ORCH_CHIEF') != '1': return
    terminal = os.environ.get('HC_TERMINAL_ID')
    pane = os.environ.get('HERDR_PANE_ID') if os.environ.get('HERDR_ENV') == '1' else None
    if not terminal and not pane: return
    payload = json.load(sys.stdin)
    prompt = (payload.get('prompt') or '').strip()
    if not prompt: return
    for path in (ROOT / 'tasks').glob('*.json'):
        try: task = json.loads(path.read_text())
        except (OSError, ValueError): continue
        backend = task.get('backend', {})
        if task.get('phase') != 'closed' and terminal and backend.get('chief') == terminal: return
        if task.get('phase') != 'closed' and pane and backend.get('chief_pane') == pane: return
    task = task_id(prompt)
    request = ROOT / 'requests' / f'{task}-planner.md'
    request.parent.mkdir(parents=True, exist_ok=True)
    request.write_text(f'Plan this request in plan mode:\n\n{prompt}\n\nStart the plan with a short `# H1` title, '
                       'then call ExitPlanMode when the plan is complete.\n')
    init = run('init', task, '--cwd', os.environ.get('AGENT_ORCH_PROJECT_CWD') or payload.get('cwd') or os.getcwd(), '--requirements', prompt,
               '--acceptance', 'Defined by the approved plan')
    if init.returncode:
        return context(f'Chief start failed before enrollment (task {task}). Tell the user; do not retry blindly. '
                       f'Reason: {(init.stderr or init.stdout).strip()[-300:]}')
    launch = run('launch', task, 'planner', '--request', str(request), '--harness', 'claude')
    if launch.returncode:
        return context(f'Task {task} is enrolled but the Planner launch failed or is uncertain. Tell the user; '
                       f'reconcile before any relaunch. Reason: {(launch.stderr or launch.stdout).strip()[-300:]}', task)
    ledger = json.loads((ROOT / 'tasks' / f'{task}.json').read_text())
    planner = ledger['workers'][-1]['name']
    context(f'You are the Chief of task {task} (ledger: {ROOT / "tasks" / (task + ".json")}). Read the chief-of-agents and '
            f'herdr-orchestration skills. Planner {planner} (Claude opus, plan mode) was launched with the request. '
            'Do not write the plan yourself: wait for the Planner to push its plan path, copy that plan unchanged into '
            'your own plan file and call ExitPlanMode. On rejection send the feedback to the Planner. '
            'After approval record it with update (with a short Japanese title), run phase implementing and launch the Implementer.', task)


if __name__ == '__main__':
    try: main()
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        sys.exit(0)
