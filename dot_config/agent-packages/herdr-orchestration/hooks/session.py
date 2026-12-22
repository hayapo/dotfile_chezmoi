#!/usr/bin/env python3
"""Scoped lifecycle restoration and OSC 7501. Never approves permissions."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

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


def ledger_match(task, path, tui, terminal, record, role, labels):
    """(belongs, role from the ledger, adapter) for one parsed ledger."""
    adapter = task.get('backend', {}).get('adapter', 'hc-herdr-app')
    candidate_role = None
    if adapter == 'herdr-tui':
        if not tui: return False, None, adapter
        if (task['backend'].get('chief_pane') == terminal and
                ((task['backend'].get('chief_terminal_id') and
                  task['backend'].get('chief_terminal_id') == record.get('terminal_id')) or
                 (task['backend'].get('chief_session_id') and
                  task['backend'].get('chief_session_id') == record.get('agent_session', {}).get('value')) or
                 (task['backend'].get('chief_agent') and
                  task['backend'].get('chief_agent') == record.get('name')) or
                 (not task['backend'].get('chief_terminal_id') and
                  not task['backend'].get('chief_session_id') and
                  not task['backend'].get('chief_agent')))):
            belongs = task['phase'] != 'closed'; candidate_role = 'chief'
        else:
            matches = [w for w in task['workers'] if w.get('backend', {}).get('pane') == terminal and
                       w['name'] == record.get('name')]
            if len(matches) != 1: return False, None, adapter
            candidate_role = matches[0]['role']; belongs = True
    elif tui:
        return False, None, adapter
    elif role == 'chief':
        belongs = task['backend']['chief'] == terminal and task['phase'] != 'closed'
    else:
        belongs = (labels.get('orchestration.task') == task['id'] and
                   labels.get('orchestration.owner') == task['backend']['owner'] and
                   any(w['name'] == record.get('name') and w['role'] == role and
                       w['backend'].get('terminal', terminal) == terminal for w in task['workers']))
    return bool(belongs), candidate_role, adapter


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
    terminal = os.environ.get('HC_TERMINAL_ID')
    tui = os.environ.get('HERDR_ENV') == '1'
    if not terminal and not tui: return  # ordinary session: no output, no log
    # Codex's shared daemon keeps the first terminal's environment, so HC_TERMINAL_ID may belong to
    # another terminal. Only the per-terminal launcher (codex-herdr) sets AGENT_ORCH_CODEX_LOCAL.
    if (terminal and not tui and os.environ.get('CODEX_THREAD_ID') and os.environ.get('CLAUDECODE') != '1'
            and os.environ.get('AGENT_ORCH_CODEX_LOCAL') != '1'): return
    info['env'] = 'herdr' if tui and not terminal else 'hc'
    payload = json.load(sys.stdin)
    event = payload.get('hook_event_name', '')
    if event == 'SessionStart':
        info['event'] = event
        source = payload.get('source')
        info['source'] = 'none' if source is None else source if isinstance(source, str) and source in SOURCES else 'other'
        pane_env = terminal if terminal else os.environ.get('HERDR_PANE_ID')
        if pane_env: info['pane'] = pane_env if re.fullmatch(r'[A-Za-z0-9_:./-]{1,64}', pane_env) else 'invalid'
    labels = {}
    if terminal:
        result = subprocess.run(['hc', 'get', '--json', terminal], capture_output=True, text=True, timeout=5)
        if result.returncode: return
        record = json.loads(result.stdout)
        labels = record.get('labels', {})
        if record.get('address') != terminal: return
        role = labels.get('orchestration.role')
    else:
        terminal = os.environ.get('HERDR_PANE_ID')
        if not terminal: return
        # Herdr may not have registered the agent yet at SessionStart, so only that event retries.
        record = lookup_agent(terminal, LOOKUP_ATTEMPTS if event == 'SessionStart' else 1, info)
        info['lookup'] = 'ok' if record else 'failed'
        if not record: return
        role = None
    tasks = []
    ledger = None
    root = Path.home() / '.local/state/agent-orchestration/tasks'
    for path in root.glob('*.json'):
        info['ledgers'] += 1
        try: task = json.loads(path.read_text()); belongs, candidate_role, adapter = ledger_match(
            task, path, tui, terminal, record, role, labels)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            info['skipped'] += 1; continue  # one bad ledger must not hide the others
        if belongs:
            tasks.append(str(path)); role = candidate_role if adapter == 'herdr-tui' else role
            ledger = ledger or task
    manual_chief = not tasks
    info['manual'] = 'yes' if manual_chief else 'no'
    if manual_chief:
        # A launched worker already has orchestration labels (hc) or a ledger
        # entry (herdr-tui). An unassigned, verified Herdr agent is Chief.
        if not tui and any(key.startswith('orchestration.') for key in labels) and role != 'chief':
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
    if state and not tui:
        try:
            with open('/dev/tty', 'w') as tty:
                tty.write('\x1b]7501;state=' + state + ':app=agent-orchestration\x1b\\')
                tty.flush()
        except OSError:
            # Readiness must remain unreported if there is no PTY.
            pass
    if event == 'PreToolUse' and role == 'planner' and ledger and payload.get('tool_name') == 'ExitPlanMode':
        return hand_over_plan(payload, ledger, terminal, tui)
    out = {}
    if event == 'SessionStart':
        backend = 'herdr-tui' if tui else 'hc-herdr-app'
        if manual_chief:
            context = (f'Orchestration role: chief. Backend: {backend}. '
                       'This is a verified Herdr agent with no enrolled task. Read the chief-of-agents and '
                       'herdr-orchestration skills; in herdr-tui also read the herdr skill. '
                       'Coordinate as Chief. Create a task ledger with agent-orchestration init only after '
                       'requirements and acceptance are known. Do not launch workers before enrollment.')
            if os.environ.get('AGENT_ORCH_CHIEF_PROFILE') != 'hardened':
                context += (' This session was not started with `agent-orchestration chief`, so init will refuse. '
                            'Before enrolling, ask the user to start the Chief with `agent-orchestration chief`.')
            info['printed'] = 'manual'
        else:
            duty = ('Coordinate only. Delegate plans/code/tests/review through the enrolled backend. No native subagents.'
                    if role == 'chief' else 'Execute only your assigned role. Never delegate or start agents.')
            context = (f'Orchestration role: {role}. Backend: {backend}. {duty} Read chief-of-agents and herdr-orchestration skills. '
                       'Restore requirements, plan version, acceptance, progress, artifacts and unresolved issues from ledgers: '
                       + ', '.join(tasks) + '. Reconcile live backend IDs before acting; do not infer success from idle. '
                       'Checkpoint ledger before compaction. Chief completion reports do not authorize cleanup.')
            info['printed'] = 'enrolled'
        out['additionalContext'] = context
    # Only Claude understands sessionTitle; it is set once and only when it changes.
    if (title and os.environ.get('CLAUDECODE') == '1' and title != payload.get('session_title')
            and event in ('SessionStart', 'UserPromptSubmit')):
        out['sessionTitle'] = title
    if out: print(json.dumps({'hookSpecificOutput': {'hookEventName': event, **out}}))


def hand_over_plan(payload, task, pane, tui):
    # Push the plan path to the Chief and deny, so the Planner stays in plan mode for revisions.
    plan = (payload.get('tool_input') or {}).get('planFilePath')
    if not plan: return
    if tui:
        script = Path(__file__).resolve().parent.parent / 'scripts/orchestrate.py'
        argv = [sys.executable, str(script), 'notify', task['id'], '--worker', pane,
                '--state', 'complete', '--message', f'plan: {plan}']
    else:
        argv = ['hc', 'send', '--json', task['backend']['chief'], f'{task["id"]} / planner / complete: plan: {plan}']
    if subprocess.run(argv, capture_output=True, text=True, timeout=30).returncode: return
    reason = ('The plan was handed to the Chief. Stay in plan mode, end this turn and wait for Chief feedback; '
              'revise the same plan file and call ExitPlanMode again if feedback arrives.')
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                             'permissionDecisionReason': reason}}))


if __name__ == '__main__':
    run()  # always exits 0
