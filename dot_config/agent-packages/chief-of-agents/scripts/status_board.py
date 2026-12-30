"""Read-only board of open tasks and their workers, for the terminal (Rex) and herdr-app's task-board mod."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata

from apps import APPS

PHASES = {'planning': '計画中', 'implementing': '実装中', 'verifying': '検証中',
          'awaiting-user': 'あなたの確認待ち', 'cleanup-pending': '片付け待ち'}
ROLES = {'planner': '計画', 'implementer': '実装', 'reviewer': 'レビュー', 'tester': 'テスト'}
WAITS = {'permission': '許可待ち', 'question': '回答待ち', 'auth': '認証待ち'}
ASSIGNMENT = {'assigned', 'launching', 'lost', 'closed', 'delivery-uncertain',
              'delivery-submitted-unconfirmed', 'awaiting-reassignment'}
COLORS = {'working': '33', 'blocked': '1;31', 'done': '94', 'idle': '', 'dim': '2'}
MAX_WIDTH = 200
REFRESH = 3
PR_REFRESH = 60
CHIEF_TONES = {'作業中': 'working', '入力待ち': 'blocked', 'エラー': 'blocked', '不在': 'dim'}
JOINTS = {'│  ': '│', '│ ─': '├', '│──': '┼', '│─ ': '┤', '╷ ─': '╭', '╷──': '┬', '╵ ─': '╰', '╵──': '┴', ' ──': '─'}
PR_STATES = {'OPEN': 'オープン', 'MERGED': 'マージ済み', 'CLOSED': 'クローズ'}


def live_records(app, addresses):
    """{address: {status, status_ms}} of the live terminals among addresses."""
    return APPS[app].live_records(addresses)


def one_line(text):
    return ' '.join(''.join(c if unicodedata.category(c)[0] != 'C' else ' ' for c in str(text or '')).split())


def title(task):
    if task.get('title'): return one_line(task['title'])
    first = next((l for l in task['requirements'].splitlines() if l.strip()), task['id'])
    first = re.split(r'(?<=。)', one_line(first).lstrip('▎#>- '))[0]
    return first if len(first) <= 80 else first[:79] + '…'


def last_note(task, worker):
    return next((n for n in reversed(task.get('notifications', [])) if n.get('worker') == worker['name']), {})


def worker_state(task, worker, records):
    """(label, tone) of one worker. records is None when its app could not be asked."""
    progress = worker['progress']
    if progress == 'closed': return '終了', 'dim'
    live = APPS[worker['backend']['app']].LIVE_STATUS
    # herdr-tui and sbx workers report no live status here, only notifications.
    if not live or worker.get('sandbox'):
        if progress == 'lost': return '消失', 'blocked'
        if live and records is not None and worker['backend'].get('address') not in records: return '消失', 'blocked'
        return {'blocked': ('ブロックを報告', 'blocked'), 'complete': ('完了を報告', 'done'),
                'start': ('作業中(報告)', 'working'), 'progress': ('作業中(報告)', 'working'),
                }.get(last_note(task, worker).get('state'), ('報告なし', 'idle'))
    if records is None: return '状態不明', 'idle'
    record = records.get(worker['backend'].get('address'))
    if not record: return ('起動中', 'working') if progress == 'launching' else ('消失', 'blocked')
    status = record.get('status')
    if not status: return 'エージェント終了', 'blocked'
    if status['state'] == 'working': return '作業中', 'working'
    if status['state'] == 'blocked': return WAITS.get(status.get('kind'), '入力待ち'), 'blocked'
    if status['state'] == 'error': return 'エラー', 'blocked'
    if progress == 'delivery-uncertain': return '停止中(指示が未達の可能性)', 'blocked'
    if progress == 'awaiting-reassignment': return '停止中(再検証の依頼待ち)', 'idle'
    if worker.get('verification') and worker.get('accepted_revision') != task.get('revision'):
        return '報告済み(古い版の結果)', 'idle'
    if worker.get('verification') or re.match(r'complete|done', progress): return '報告済み', 'done'
    return '停止中(指示待ち)', 'idle'


def files(artifacts):
    """The artifacts that are files here; the rest are notes or gone."""
    return [a for a in dict.fromkeys(artifacts) if isinstance(a, str) and a.startswith('/') and os.path.isfile(a)]


def documents(task):
    """(plan path or None, the other files). The ledger has no field for the plan: it is the file in a plans folder."""
    found = files([*task['artifacts'], *(a for w in task['workers'] for a in w.get('artifacts', []))])
    plan = next((f for f in found if Path(f).parent.name == 'plans' and not f.endswith('-report.md')), None)
    return plan, [f for f in found if f != plan]


def report(task, path):
    """A report with a name for people: its worker's role, and what else the file name says."""
    stem = Path(path).stem.removeprefix(task['id'] + '-')
    role = next((r for r in ROLES if r in stem), None)
    if not role: return dict(path=path, label=stem)
    rest = ' '.join(w for w in re.split(r'[-_]+', stem.replace(role, '')) if w and w != 'report')
    return dict(path=path, label=f'{ROLES[role]}の報告書' + (f'（{rest}）' if rest else ''))


def share_reports(task, workers, reports):
    """Give each report no shown worker recorded to the newest worker whose role is in its name; return the rest."""
    roles = {w['name']: w['role'] for w in task['workers']}
    left = []
    for path in reports:
        item = report(task, path)
        if any(item in w['reports'] for w in workers): continue
        owner = next((w for w in reversed(workers) if roles[w['name']] in Path(path).name), None)
        (owner['reports'] if owner else left).append(item)
    return left


def worker_view(task, worker, records):
    records = records.get(worker['backend']['app'], {})
    label, tone = worker_state(task, worker, records)
    address = worker['backend'].get('address')
    record = (records or {}).get(address) or {}
    note = last_note(task, worker)
    detail = (record.get('status') or {}).get('msg') or note.get('message')
    if not detail and worker['progress'] not in ASSIGNMENT: detail = worker['progress']
    since = record.get('status_ms') or (note['time'] * 1000 if note.get('time') else None)
    return dict(role=ROLES.get(worker['role'], worker['role']), name=worker['name'], label=label, tone=tone,
                detail=one_line(detail), since=since,
                app=worker['backend']['app'], terminal=address if record else None,
                reports=[report(task, f) for f in files(worker.get('artifacts', []))])


def chief_view(task, records):
    app, address = task['backend']['chief']['app'], task['backend']['chief']['address']
    where = address if len(address) <= 12 else app  # what people see; Rex IDs say nothing to them
    if not APPS[app].LIVE_STATUS: return dict(app=app, address=address, where=where, label='', present=True)
    records = records.get(app, {})
    if records is None: return dict(app=app, address=address, where=where, label='状態不明', present=True)
    status = (records.get(address) or {}).get('status')
    if not status: return dict(app=app, address=address, where=where, label='不在', present=False)
    label = {'working': '作業中', 'blocked': '入力待ち', 'error': 'エラー'}.get(status['state'], '待機中')
    return dict(app=app, address=address, where=where, label=label, present=True)


def branch_of(task, chief):
    if task['phase'] == 'implementing' and chief['present']:  # The editing task has the cwd to itself.
        try:
            result = subprocess.run(['git', 'branch', '--show-current'], cwd=task['cwd'],
                                    capture_output=True, text=True, timeout=10)
            if result.stdout.strip(): return result.stdout.strip()
        except (OSError, subprocess.TimeoutExpired): pass
    return task.get('branch')


def find_pr(cwd, branch):
    """The branch's open PR, else its newest one, else None. Raises when GitHub cannot be asked."""
    result = subprocess.run(['gh', 'pr', 'list', '--head', branch, '--state', 'all', '--json', 'number,state,isDraft,url'],
                            cwd=cwd, capture_output=True, text=True, timeout=10)
    if result.returncode: raise RuntimeError(result.stderr.strip()[:200])
    found = sorted(json.loads(result.stdout), key=lambda p: (p['state'] == 'OPEN', p['number']))
    if not found: return None
    pr = found[-1]
    draft = pr['state'] == 'OPEN' and pr['isDraft']
    return dict(number=pr['number'], url=pr['url'], label='ドラフト' if draft else PR_STATES.get(pr['state'], pr['state']))


def pull_requests(root, wanted):
    """{(cwd, branch): PR or None}, cached so that each branch is asked about once per PR_REFRESH.

    A failed lookup keeps the last known answer; a pair never answered is left out."""
    path = root / 'pr-cache.json'
    try: cache = {(e['cwd'], e['branch']): e for e in json.loads(path.read_text())}
    except (OSError, ValueError, KeyError, TypeError): cache = {}
    now = time.time()
    stale = [k for k in wanted if now - cache.get(k, {}).get('asked', 0) >= PR_REFRESH]

    def ask(key):
        entry = {**cache.get(key, {}), 'cwd': key[0], 'branch': key[1], 'asked': now}
        try: entry['pr'] = find_pr(*key)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired): pass
        return key, entry

    if stale:
        with ThreadPoolExecutor(4) as pool: cache.update(pool.map(ask, stale))
        try:
            fd, tmp = tempfile.mkstemp(dir=root)
            with os.fdopen(fd, 'w') as out: json.dump([cache[k] for k in wanted], out, ensure_ascii=False)
            os.replace(tmp, path)
        except OSError: pass  # Read-only sandbox: just ask again next time.
    return {k: cache[k]['pr'] for k in wanted if 'pr' in cache[k]}


def worked_at(mtime, workers):
    """Local time of the last ledger change or worker status change."""
    last = datetime.fromtimestamp(max([mtime, *(w['since'] / 1000 for w in workers if w['since'])]))
    return last.strftime('%m/%d %H:%M' if last.year == datetime.now().year else '%Y/%m/%d %H:%M')


def board(root):
    tasks, errors, addresses = [], [], {}
    for path in (root / 'tasks').glob('*.json'):
        try:
            task = json.loads(path.read_text())
            if task['phase'] == 'closed': continue
            live = [(p['app'], p['address']) for p in (task['backend']['chief'], *(w['backend'] for w in task['workers']))
                    if p.get('address') and APPS[p['app']].LIVE_STATUS]
            tasks.append((path.stat().st_mtime, task))
            for app, address in live: addresses.setdefault(app, set()).add(address)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc: errors.append(f'{path.name}: {exc!r}')
    tasks.sort(key=lambda item: item[0], reverse=True)
    records = {}  # by app; None when the app could not be asked
    for app, wanted in addresses.items():
        try: records[app] = live_records(app, wanted)
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
            records[app] = None
            errors.append(f'{app} に接続できません: {exc}')
    views = []
    for mtime, task in tasks:
        chief = chief_view(task, records)
        # A dead worker replaced by a newer one of its role says nothing about the task now.
        workers = [w for i, w in enumerate(task['workers']) if w['progress'] not in ('lost', 'closed')
                   or not any(n['role'] == w['role'] for n in task['workers'][i + 1:])]
        workers = [worker_view(task, w, records) for w in workers]
        worked = worked_at(mtime, workers)
        plan, reports = documents(task)
        if not chief['present']: workers = [w for w in workers if w['terminal']]
        reports = share_reports(task, workers, reports)
        views.append(dict(id=task['id'], title=title(task), phase=PHASES.get(task['phase'], task['phase']),
                          needs_user=task['phase'] == 'awaiting-user', progress=one_line(task.get('progress')),
                          cwd=task['cwd'], plan=plan, reports=reports, chief=chief, workers=workers,
                          worked=worked, branch=branch_of(task, chief)))
    wanted = {(v['cwd'], v['branch']) for v in views if v['branch'] and v['branch'] not in ('main', 'master')}
    prs = pull_requests(root, wanted)
    for v in views:
        v['pr'] = prs.get((v['cwd'], v['branch']))
        v['pr_unknown'] = (v['cwd'], v['branch']) in wanted - prs.keys()
    views.sort(key=lambda v: not v['chief']['present'])
    return dict(tasks=views, errors=errors)


def ago(ms):
    if not ms: return ''
    minutes = max(0, int(time.time() - ms / 1000)) // 60
    if minutes < 60: return f'{minutes}分'
    return f'{minutes // 60}時間' if minutes < 1440 else f'{minutes // 1440}日'


def width(text):
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in text)


def fit(text, columns):
    if width(text) <= columns: return text
    while text and width(text) >= columns: text = text[:-1]
    return text + '…'


def pad(text, columns):
    return text + ' ' * (columns - width(text))


def wrap(text, columns, rows):
    """text on at most rows lines; the last one is cut to fit."""
    lines = []
    while width(text) > columns and len(lines) < rows - 1:
        cut = 1
        while width(text[:cut + 1]) <= columns: cut += 1
        space = text.rfind(' ', cut // 2, cut + 1)  # Do not break inside a word when a space is near.
        if space > 0 and text[cut - 1].isascii() and text[cut].isascii(): cut = space
        lines.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    return [*lines, fit(text, columns)]


def paint(text, code, color, url=None):
    if not color: return text
    if code: text = f'\x1b[{code}m{text}\x1b[0m'
    return f'\x1b]8;;{url}\x1b\\{text}\x1b]8;;\x1b\\' if url else text


def row(left, columns, color, right=()):
    """One line exactly columns wide from (text, ANSI code[, link]) parts; the left ones give way."""
    room = columns - sum(width(part[0]) for part in right)
    out = []
    for text, *style in left:
        text = fit(text, max(0, room)) if room > 0 else ''
        room -= width(text)
        out.append(paint(text, style[0], color, *style[1:]))
    return ''.join(out) + ' ' * max(0, room) + ''.join(paint(part[0], part[1], color) for part in right)


def node(lines, columns, code, color):
    """A box around lines of (text, ANSI code) parts."""
    side = paint('│', code, color)
    return [paint('╭' + '─' * (columns - 2) + '╮', code, color),
            *(f'{side} {row(left, columns - 4, color, right)} {side}' for left, right in lines),
            paint('╰' + '─' * (columns - 2) + '╯', code, color)]


def graph(task, columns, color, tint):
    """The Chief's box joined to one box per worker: beside it, or below it when narrow."""
    chief, workers = task['chief'], task['workers']
    narrow = columns < 64
    left = columns if narrow else 28
    code = lambda tone: tint(COLORS[tone])
    tone = CHIEF_TONES.get(chief['label'], 'idle')
    root = node([([('♛ Chief', tint('1'))], [(f" {chief['where']}", '2')]),
                 ([('● ' + (chief['label'] or '状態不明'), code(tone))], [])], left, code(tone) or '2', color)
    if not workers: return [line + ' ' * (columns - left) for line in root]
    link_width = 4 if narrow else 7
    boxes = []
    for w in workers:
        about = ' · '.join(t for t in (w['name'], w['detail']) if t)
        room = columns - link_width - (0 if narrow else left)
        about = wrap(about, room - 4, 5 if w['tone'] == 'blocked' else 1)
        boxes.append(node([([(w['role'], tint('1')), ('  ● ' + w['label'], code(w['tone']))], [(' ' + ago(w['since']), '2')]),
                           *(([(text, '2')], []) for text in about)], room, code(w['tone']) or '2', color))
    owners = [w for w, box in zip(workers, boxes) for _ in box]
    top = 0 if narrow else (len(owners) - len(root)) // 2
    start = -1 if narrow else top + 1  # The line the Chief's edge leaves from.
    ends = [sum(map(len, boxes[:i])) + 1 for i in range(len(boxes))]
    first, last = min(start, ends[0]), max(start, ends[-1])
    lines = list(root) if narrow else []
    for y, text in enumerate(line for box in boxes for line in box):
        above, below = first < y <= last, first <= y < last
        joint = JOINTS.get(('│' if above and below else '╵' if above else '╷' if below else ' ')
                           + ('─' if y == start else ' ') + ('─' if y in ends else ' '), ' ')
        lead = ' ' if narrow else (root[y - top] if 0 <= y - top < len(root) else ' ' * left) + \
            paint(('─' if y == start else ' ') * 3, '2', color)
        tail = '─' * (link_width - 1 - (1 if narrow else 3))
        arm = paint(tail, code(owners[y]['tone']) or '2', color) if y in ends else ' ' * len(tail)
        lines.append(lead + paint(joint, '2', color) + arm + text)
    return lines


def link(path): return Path(path).as_uri()


def card(task, columns, color, as_graph=False):
    present = task['chief']['present']
    urgent = task['needs_user'] and present
    inner = columns - 4
    narrow = inner < 64
    label_width = inner - 20 if narrow else 28
    tint = lambda code: code if present else '2'
    badge = (f" {task['phase']} ", tint('30;41' if urgent else '30;44'))
    first, *more = wrap(task['title'], inner - width(badge[0]) - 1, 2)
    rows = [row([(first, tint('1'))], inner, color, [badge]), *(row([(m, tint('1'))], inner, color) for m in more)]
    chief = f"Chief {task['chief']['where']} {task['chief']['label']}".rstrip()
    rows.append(row([(task['id'] if as_graph else f"{chief} · {task['id']}", '2')], inner, color))
    meta = [(f"最終作業 {task['worked']}  ", '2')]
    if task['pr']: meta += [(f"PR #{task['pr']['number']} {task['pr']['label']}", tint('94'), task['pr']['url']), ('  ', '')]
    elif task['branch']: meta.append(('PR 取得失敗  ' if task['pr_unknown'] else 'PR なし  ', '2'))
    rows += [row(parts, inner, color) for parts in (meta, [(task['branch'] or 'ブランチ未記録', '2')])]
    home = str(Path.home())
    if task['plan']:
        shown = task['plan'].replace(home, '~', 1) if task['plan'].startswith(home + '/') else task['plan']
        rows.append(row([('計画 ', '2'), (shown, tint('94'), link(task['plan']))], inner, color))
    for r in [*task['reports'], *(r for w in task['workers'] for r in w['reports'])]:
        rows.append(row([(r['label'], tint('94'), link(r['path']))], inner, color))
    if task['progress']: rows += [row([(l, tint(''))], inner, color) for l in wrap(task['progress'], inner, 2)]
    if task['workers'] or as_graph: rows.append(' ' * inner)
    if as_graph: rows += graph(task, inner, color, tint)
    for w in [] if as_graph else task['workers']:
        code = tint(COLORS[w['tone']])
        rows.append(row([('● ', code), (pad(w['role'], 10), tint('')), (pad(fit(w['label'], label_width - 1), label_width), code),
                         (pad(ago(w['since']), 8), '2'), ('' if narrow else f"{w['name']}  {'' if w['tone'] == 'blocked' else w['detail']}", '2')], inner, color))
        below = [w['name'], w['detail']] if narrow else []
        if w['tone'] == 'blocked' and w['detail']: below = [*below[:1], *wrap(w['detail'], inner - 2, 5)]
        rows += [row([('  ', ''), (text, '2')], inner, color) for text in below if text]
    edge = '31' if urgent else '2'
    side = paint('│', edge, color)
    return [paint('╭' + '─' * (columns - 2) + '╮', edge, color), *(f'{side} {r} {side}' for r in rows),
            paint('╰' + '─' * (columns - 2) + '╯', edge, color)]


def render(data, columns, color, as_graph=False):
    lines = [paint(fit(f'! {e}', columns), '31', color) for e in data['errors']]
    if not data['tasks']: lines.append(fit('進行中のタスクはありません', columns))
    absent = False
    for task in data['tasks']:
        if not task['chief']['present'] and not absent:
            absent = True
            lines += ['', paint(fit('Chief が不在のタスク', columns), '2', color)]
        lines += card(task, columns, color, as_graph)
    return lines


def watch(root):
    import termios
    import tty
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    top = 0
    view = root / 'board-view'  # Which view was last chosen, for the next time the board opens.
    try: as_graph = view.read_text() == 'graph'
    except OSError: as_graph = False
    try:
        tty.setcbreak(fd)
        sys.stdout.write('\x1b[?1049h\x1b[?25l\x1b]2;タスク\x07')
        data, read_at = board(root), time.monotonic()
        while True:
            if time.monotonic() - read_at >= REFRESH: data, read_at = board(root), time.monotonic()
            size = shutil.get_terminal_size()
            columns = min(MAX_WIDTH, max(30, size.columns - (4 if size.columns > 70 else 2)))
            margin = ' ' * max(0, (size.columns - columns) // 2)
            lines = render(data, columns, True, as_graph)
            rows = max(1, size.lines - 4)
            top = max(0, min(top, len(lines) - rows))
            head = row([('タスク', '1')], columns, True, [('j/k スクロール · g 切替 · q 閉じる', '2')])
            shown = ['', head, '', *lines[top:top + rows]]
            sys.stdout.write('\x1b[H' + ''.join(margin + l + '\x1b[K\n' for l in shown) + '\x1b[J')
            sys.stdout.flush()
            if select.select([fd], [], [], REFRESH)[0]:
                key = sys.stdin.buffer.raw.read(16)
                if key in (b'', b'q', b'\x1b'): return
                if key == b'g':
                    as_graph, top = not as_graph, 0
                    try: view.write_text('graph' if as_graph else 'list')
                    except OSError: pass
                top += {b'j': 3, b'\x1b[B': 3, b'k': -3, b'\x1b[A': -3}.get(key, 0)
    except KeyboardInterrupt: pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        sys.stdout.write('\x1b[?25h\x1b[?1049l')


def show(root, as_json=False, live=False):
    if live: return watch(root)
    data = board(root)
    if as_json: print(json.dumps(data, ensure_ascii=False))
    else: print('\n'.join(render(data, min(MAX_WIDTH, shutil.get_terminal_size().columns), sys.stdout.isatty())))
