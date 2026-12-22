#!/usr/bin/env python3
"""Show plans with `leaf -w` in a `plan` tab; after approval rename the plan from its `# H1`."""
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile

STATE = Path.home() / '.local/state'
PANES = STATE / 'plan-viewer/panes.json'  # TUI: plan path -> pane id; `herdr pane list` has no labels


def call(*argv, check=True):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=30)
    if result.returncode:
        if check: raise RuntimeError(f'{argv[0]} failed: {result.stderr.strip()[:200]}')
        return None
    try: return json.loads(result.stdout)
    except ValueError: return None


def sha(text, n): return hashlib.sha1(text.encode()).hexdigest()[:n]


def view_name(path):
    stem = re.sub(r'[^a-z0-9]+', '-', Path(path).stem.lower()).strip('-')[:16]
    return f'plan-{stem}-{sha(str(path), 6)}'  # <= 28 chars, hc names allow 32


def is_worker():
    terminal, pane = os.environ.get('HC_TERMINAL_ID'), os.environ.get('HERDR_PANE_ID')
    for task_file in (STATE / 'agent-orchestration/tasks').glob('*.json'):
        try: task = json.loads(task_file.read_text())
        except (OSError, ValueError): continue
        if task.get('phase') == 'closed': continue
        for worker in task.get('workers', []):
            backend = worker.get('backend', {})
            if (terminal and backend.get('terminal') == terminal) or (pane and backend.get('pane') == pane):
                return True
    return False


def load_panes():
    try: return json.loads(PANES.read_text())
    except (OSError, ValueError): return {}


def save_panes(panes):
    PANES.parent.mkdir(parents=True, exist_ok=True)
    PANES.write_text(json.dumps(panes))


def live_panes(workspace):
    data = call('herdr', 'pane', 'list', '--workspace', workspace)
    return {p['pane_id']: p for p in data['result']['panes']}


def app_open(path):
    terminal = os.environ['HC_TERMINAL_ID']
    name = view_name(path)
    running = call('hc', 'ls', '--json').get('terminals', [])
    if any(t.get('name') == name for t in running): return
    space = tab = None
    for s in call('herdr-app', 'ls')['spaces']:
        for t in s['tabs']:
            if any(x.get('terminal') == terminal for x in t['terminals']): space = s
    if not space: return
    tab = next((t['id'] for t in space['tabs'] if t.get('name') == 'plan'), None)
    created = tab is None
    if created: tab = f'tb-plan-{sha(space["id"], 8)}'
    call('hc', 'run', '--json', '--bg', '--name', name, '--cwd', str(Path(path).parent), '--outlive-parent',
         '--no-notify', '--label', f'herdr.space={space["id"]}', '--label', f'herdr.tab={tab}', 'leaf', '-w', str(path))
    if created: call('herdr-app', 'do', 'tab.rename', json.dumps({'id': tab, 'name': 'plan'}))


def app_close(path):
    call('hc', 'kill', view_name(path), check=False)


def tui_open(path):
    workspace = os.environ.get('HERDR_WORKSPACE_ID')
    if not workspace: return
    panes, live = load_panes(), live_panes(workspace)
    if panes.get(str(path)) in live: return
    tabs = call('herdr', 'tab', 'list', '--workspace', workspace)['result']['tabs']
    tab = next((t for t in tabs if t.get('label') == 'plan'), None)
    cwd = str(Path(path).parent)
    if tab is None:
        made = call('herdr', 'tab', 'create', '--workspace', workspace, '--cwd', cwd, '--label', 'plan', '--no-focus')['result']
        pane = made['root_pane']['pane_id']
    else:
        last = [p for p in live.values() if p.get('tab_id') == tab['tab_id']][-1]['pane_id']
        pane = call('herdr', 'pane', 'split', '--pane', last, '--direction', 'down', '--cwd', cwd, '--no-focus')['result']['pane']['pane_id']
    call('herdr', 'pane', 'run', pane, f'leaf -w {shlex.quote(str(path))}')
    call('herdr', 'pane', 'rename', pane, Path(path).stem[:40], check=False)
    panes[str(path)] = pane
    save_panes(panes)


def tui_close(path):
    panes = load_panes()
    pane = panes.pop(str(path), None)
    if pane: call('herdr', 'pane', 'close', pane, check=False)
    save_panes(panes)


def open_plan(path):
    if os.environ.get('HC_TERMINAL_ID'): app_open(path)
    elif os.environ.get('HERDR_ENV') == '1': tui_open(path)


def close_plan(path):
    if os.environ.get('HC_TERMINAL_ID'): app_close(path)
    elif os.environ.get('HERDR_ENV') == '1': tui_close(path)


def plan_slug(text):
    match = re.search(r'^#\s+(.+)$', text, re.M)
    return re.sub(r'[\W_]+', '-', match.group(1).lower()).strip('-')[:60] if match else ''


def rename_plan(path, text):
    """Move the plan to <H1 slug>.md in the same directory; return the new path or None."""
    path = Path(path)
    slug = plan_slug(text)
    if not slug or slug == path.stem: return None
    target, n = path.with_name(f'{slug}.md'), 2
    while target.exists():
        target = path.with_name(f'{slug}-{n}.md')
        n += 1
    path.rename(target)
    return target


def hook():
    payload = json.load(sys.stdin)
    if is_worker(): return
    if payload.get('hook_event_name') == 'PreToolUse':
        path = payload.get('tool_input', {}).get('planFilePath')
        if path: open_plan(path)
        return
    response = payload.get('tool_response') or {}
    path = response.get('filePath')
    if not path or not Path(path).exists(): return
    new = rename_plan(path, response.get('plan') or Path(path).read_text())
    if not new: return
    close_plan(path)
    open_plan(new)
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PostToolUse',
                                              'additionalContext': f'The approved plan file was renamed to {new}.'}}))


def selftest():
    assert plan_slug('# Hello, World_X!\nbody') == 'hello-world-x'
    assert plan_slug('no heading') == ''
    assert plan_slug('# ' + 'a' * 100) == 'a' * 60
    assert view_name('/tmp/Plan Ünï.md').startswith('plan-plan-n-') and len(view_name('/x/' + 'a' * 60 + '.md')) <= 32
    with tempfile.TemporaryDirectory() as d:
        a, b = Path(d, 'auto-name.md'), Path(d, 'my-plan.md')
        a.write_text('# My plan\n')
        b.write_text('taken')
        assert rename_plan(a, a.read_text()) == Path(d, 'my-plan-2.md') and not a.exists()
        c = Path(d, 'x.md')
        c.write_text('no heading')
        assert rename_plan(c, 'no heading') is None and c.exists()
        same = Path(d, 'my-plan-2.md')
        assert rename_plan(same, '# My plan 2') is None
    print('ok')


if __name__ == '__main__':
    try:
        mode = sys.argv[1] if len(sys.argv) > 1 else ''
        if mode == 'hook': hook()
        elif mode == 'open' and len(sys.argv) > 2: open_plan(Path(sys.argv[2]).resolve())
        elif mode == 'selftest': selftest()
        else: sys.exit('usage: plan_view.py hook | open PATH | selftest')
    except (OSError, ValueError, KeyError, IndexError, TypeError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f'plan-viewer: {error}', file=sys.stderr)
