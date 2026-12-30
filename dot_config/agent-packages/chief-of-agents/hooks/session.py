#!/usr/bin/env python3
"""Scoped lifecycle restoration and OSC 7501. Never approves permissions."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

SCRIPT = Path.home() / '.config/agent-packages/chief-of-agents/scripts/orchestrate.py'
ROLES = {'chief', 'planner', 'implementer', 'reviewer', 'tester'}
SOURCES = {'startup', 'resume', 'clear', 'compact'}
LOG_LIMIT = 100_000
HOOK_DEADLINE = 8  # seconds from hook start for lookup + rename, leaving margin under the 10 s hook timeout
LOOKUP_ATTEMPTS, LOOKUP_TIMEOUT, LOOKUP_BUDGET = 3, 2, 6  # attempts, seconds each, seconds overall (hook timeout is 10)


def lookup_agent(pane, attempts, info):
    """`herdr agent get` for the pane; only a record whose pane_id equals the pane counts. None on failure."""
    deadline = time.monotonic() + LOOKUP_BUDGET
    for attempt in range(1, attempts + 1):
        info['attempt'] = attempt
        try:
            result = subprocess.run(['herdr', 'agent', 'get', pane], capture_output=True, text=True,
                                    timeout=LOOKUP_TIMEOUT)
            if result.returncode: info['reason'] = 'exit'
            else:
                response = json.loads(result.stdout)
                data = response.get('result', response)
                record = data.get('agent', data.get('pane', data))
                if record.get('pane_id') == pane: return record
                info['reason'] = 'mismatch'
        except subprocess.TimeoutExpired: info['reason'] = 'timeout'
        except (ValueError, AttributeError): info['reason'] = 'parse'
        except OSError: info['reason'] = 'oserror'
        if attempt < attempts and time.monotonic() + 1 < deadline: time.sleep(1)
        else: break
    return None


def write_log(info):
    """One fixed-key line per SessionStart; never environment, payloads, paths or ledger contents."""
    try:
        path = Path.home() / '.local/state/agent-orchestration/hook.log'
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if path.stat().st_size > LOG_LIMIT: os.replace(path, path.with_name('hook.log.1'))
        except FileNotFoundError: pass
        line = ' '.join(f'{key}={info.get(key, "none")}' for key in (
            'time', 'event', 'source', 'env', 'pane', 'lookup', 'attempt', 'reason', 'role', 'manual',
            'ledgers', 'skipped', 'printed', 'error', 'ms')) + '\n'
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, 'w') as handle: handle.write(line)
    except OSError:
        pass


def current_app():
    """(app, address) of this terminal, or (None, None) in an ordinary session."""
    script = Path.home() / '.config/agent-orchestration/current-app.sh'
    result = subprocess.run(['sh', str(script)], capture_output=True, text=True, timeout=5)
    return result.stdout.strip().split(maxsplit=1) if result.returncode == 0 else (None, None)


def ledger_role(task, app, terminal, record, labels):
    """The role this terminal has in one parsed ledger, or None."""
    chief = task['backend']['chief']
    if (chief['app'], chief['address']) == (app, terminal):
        if task['phase'] == 'closed' or (app == 'hc-herdr-app' and labels.get('orchestration.role') != 'chief'): return None
        if app == 'herdr-tui':
            known = [(chief.get('terminal_id'), record.get('terminal_id')), (chief.get('agent'), record.get('name')),
                     (chief.get('agent_session'), record.get('agent_session', {}).get('value'))]
            if any(k for k, _ in known) and not any(k and k == now for k, now in known): return None
        return 'chief'
    for w in task['workers']:
        address = w['backend'].get('address')
        # The first event can arrive before the launch has recorded the address; herdr-tui records it first.
        if (w['backend'].get('app') != app or w['name'] != record.get('name')
                or address != terminal and (address or app == 'herdr-tui')): continue
        if app == 'hc-herdr-app' and (labels.get('orchestration.task') != task['id'] or labels.get('orchestration.role') != w['role']
                                      or labels.get('orchestration.owner') != task['backend']['owner']): continue
        return w['role']
    return None


def run():
    started = time.monotonic()
    info = {'started': started, 'lookup': 'n/a', 'printed': 'no', 'ledgers': 0, 'skipped': 0, 'manual': 'no', 'error': 'none'}
    try: main(info)
    except Exception as exc:
        # The hook always exits 0: no environment/transcript output, and no effect on ordinary sessions.
        info['error'] = type(exc).__name__
    try:
        if info.get('event') == 'SessionStart':
            info['time'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            info['ms'] = int((time.monotonic() - started) * 1000)
            write_log(info)
    except Exception:
        pass


def main(info):
    app, terminal = current_app()
    if not app: return  # ordinary session: no output, no log
    tui = app == 'herdr-tui'
    info['env'] = {'hc-herdr-app': 'hc', 'herdr-tui': 'herdr'}.get(app, app)
    payload = json.load(sys.stdin)
    event = payload.get('hook_event_name', '')
    if event == 'SessionStart':
        info['event'] = event
        source = payload.get('source')
        info['source'] = 'none' if source is None else source if isinstance(source, str) and source in SOURCES else 'other'
        info['pane'] = terminal if re.fullmatch(r'[A-Za-z0-9_:./-]{1,64}', terminal) else 'invalid'
    labels = {}
    if app == 'hc-herdr-app':
        result = subprocess.run(['hc', 'get', '--json', terminal], capture_output=True, text=True, timeout=5)
        if result.returncode: return
        record = json.loads(result.stdout)
        labels = record.get('labels', {})
        if record.get('address') != terminal: return
    elif tui:
        # Herdr may not have registered the agent yet at SessionStart, so only that event retries.
        record = lookup_agent(terminal, LOOKUP_ATTEMPTS if event == 'SessionStart' else 1, info)
        info['lookup'] = 'ok' if record else 'failed'
        if not record: return
    else: record = {'name': os.environ.get('AGENT_ORCH_WORKER')}
    role = None
    tasks = []
    ledger = None
    root = Path.home() / '.local/state/agent-orchestration/tasks'
    for path in root.glob('*.json'):
        info['ledgers'] += 1
        try:
            task = json.loads(path.read_text())
            found = ledger_role(task, app, terminal, record, labels)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            info['skipped'] += 1; continue  # one bad ledger must not hide the others
        if found:
            tasks.append(str(path)); role = found
            ledger = ledger or task
    manual_chief = not tasks
    info['manual'] = 'yes' if manual_chief else 'no'
    if manual_chief:
        # A launched worker already has orchestration labels (hc) or a ledger
        # entry (herdr-tui). An unassigned, verified Herdr agent is Chief; in Rex
        # only a session started with `agent-orchestration chief` is.
        if any(key.startswith('orchestration.') for key in labels) and labels.get('orchestration.role') != 'chief': return
        if app == 'rex' and os.environ.get('AGENT_ORCH_CHIEF') != '1':
            info.pop('event', None)  # ordinary session: no log
            return
        role = 'chief'
    info['role'] = role if role in ROLES else 'none'
    # Chief sessions are named chief-<task>; workers use their ledger name.
    title = None
    if ledger: title = 'chief-' + ledger['id'] if role == 'chief' else record.get('name')
    if tui and role == 'chief' and event == 'SessionStart':
        # Herdr's agent record is the identity check; rename only this verified pane.
        # The rename shares one deadline with the lookup (hook timeout is 10 s); a failed rename is non-fatal.
        try:
            subprocess.run(['herdr', 'agent', 'rename', terminal, title or 'chief'], capture_output=True, text=True,
                           timeout=max(1, HOOK_DEADLINE - (time.monotonic() - info['started'])))
        except (subprocess.TimeoutExpired, OSError):
            pass
    # Hooks' stdout belongs to harness JSON, so emit OSC to the controlling PTY.
    state = {'SessionStart': 'idle', 'UserPromptSubmit': 'working',
             'PreToolUse': 'working', 'PermissionRequest': 'blocked',
             'Stop': 'idle', 'SessionEnd': 'done'}.get(event)
    # Herdr's TUI and Claude Code in Rex report the state themselves.
    if state and not tui and not (app == 'rex' and os.environ.get('CLAUDECODE') == '1'):
        try:
            with open('/dev/tty', 'w') as tty:
                tty.write('\x1b]7501;state=' + state + ':app=agent-orchestration\x1b\\')
                tty.flush()
        except OSError:
            # Readiness must remain unreported if there is no PTY.
            pass
    if event == 'PreToolUse' and role == 'planner' and ledger and payload.get('tool_name') == 'ExitPlanMode':
        return hand_over_plan(payload, ledger, record['name'])
    out = {}
    if event == 'SessionStart':
        skill = 'rex-orchestration' if app == 'rex' else 'herdr-orchestration'
        if manual_chief:
            context = (f'Orchestration role: chief. App: {app}. '
                       'This is a verified session with no enrolled task. Read the chief-of-agents and '
                       f'{skill} skills; in herdr-tui also read the herdr skill. '
                       'Coordinate as Chief. Create a task ledger with agent-orchestration init only after '
                       'requirements and acceptance are known. Do not launch workers before enrollment.')
            if os.environ.get('AGENT_ORCH_CHIEF_PROFILE') != 'hardened':
                context += (' This session was not started with `agent-orchestration chief`, so init will refuse. '
                            'Before enrolling, ask the user to start the Chief with `agent-orchestration chief`.')
            info['printed'] = 'manual'
        else:
            duty = ('Coordinate only. Delegate plans/code/tests/review through the enrolled backend. No native subagents.'
                    if role == 'chief' else 'Execute only your assigned role. Never delegate or start agents.')
            context = (f'Orchestration role: {role}. App: {app}. {duty} Read chief-of-agents and {skill} skills. '
                       'Restore requirements, plan version, acceptance, progress, artifacts and unresolved issues from ledgers: '
                       + ', '.join(tasks) + '. Reconcile live terminals before acting; do not infer success from idle. '
                       'Checkpoint ledger before compaction. Chief completion reports do not authorize cleanup.')
            info['printed'] = 'enrolled'
        out['additionalContext'] = context
    # Only Claude understands sessionTitle; it is set once and only when it changes.
    if (title and os.environ.get('CLAUDECODE') == '1' and title != payload.get('session_title')
            and event in ('SessionStart', 'UserPromptSubmit')):
        out['sessionTitle'] = title
    if out: print(json.dumps({'hookSpecificOutput': {'hookEventName': event, **out}}))


def hand_over_plan(payload, task, worker):
    # Push the plan path to the Chief and deny, so the Planner stays in plan mode for revisions.
    plan = (payload.get('tool_input') or {}).get('planFilePath')
    if not plan: return
    argv = [sys.executable, str(SCRIPT), 'notify', task['id'], '--worker', worker, '--state', 'complete', '--message', f'plan: {plan}']
    if subprocess.run(argv, capture_output=True, text=True, timeout=30).returncode: return
    reason = ('The plan was handed to the Chief. Stay in plan mode, end this turn and wait for Chief feedback; '
              'revise the same plan file and call ExitPlanMode again if feedback arrives.')
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                             'permissionDecisionReason': reason}}))


if __name__ == '__main__':
    run()  # always exits 0
