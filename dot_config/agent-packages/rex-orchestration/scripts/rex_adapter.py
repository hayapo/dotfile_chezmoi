"""Rex terminal operations for agent-orchestration. A worker is one block (pane) of its Chief's worker window (tab)."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

# Rex puts its CLI on PATH only inside its own terminals.
BUNDLED = Path.home() / 'Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex'
NOT_FOUND = 3  # exit status


class Missing(RuntimeError):
    """The named block, window or session does not exist."""


def rex(*args):
    result = subprocess.run([shutil.which('rex') or str(BUNDLED), '--autostart=false', *args],
                            capture_output=True, text=True, timeout=45)
    if result.returncode:
        detail = (result.stderr.strip().splitlines() or ['no diagnostic output'])[-1][:240]
        if 'not permitted' in detail:
            detail = 'the sandbox denied its socket; request escalation for this exact command and wait for the user'
        raise (Missing if result.returncode == NOT_FOUND else RuntimeError)(f'rex {args[0]} failed: {detail}')
    return json.loads(result.stdout) if result.stdout.strip() else {}


def block(address):
    """The block's record; a full block ID also names the session that holds it."""
    return rex('block', 'inspect', '-s', address, address, '--json')['block']


def child_pid(address):
    return (rex('block', 'call', '-s', address, '-b', address, 'process').get('child') or {}).get('pid')


def panes(layout):
    """(block ID, width, height) of every pane in a tiled layout."""
    if 'split' in layout: return panes(layout['split']['before']) + panes(layout['split']['after'])
    return [(layout['block_id'], *layout['rect'][2:])]


def labelled(name):
    """Blocks with this label, for a launch whose reply was lost."""
    return [b['block_id'] for s in rex('session', 'ls', '--json')['sessions']
            for b in rex('block', 'ls', '-s', s['session_id'], '--json')['blocks'] if b.get('label') == name]


def epoch_ms(text):
    # Python 3.9 reads only fractions of 3 or 6 digits.
    return int(datetime.fromisoformat(re.sub(r'\.\d+', '', text).replace('Z', '+00:00')).timestamp() * 1000) if text else None


class Rex:
    NAME = 'rex'
    LIVE_STATUS, POPUP = True, False
    VALIDATION = (('-rex',), ('resume', 'compact', 'ordinary_session_noop', 'focus', 'cleanup',
                              'notification_recovery', 'handover'), ('rex',))

    def own(self, address):
        block(address)
        return {}

    def mark(self, chief, task_id): pass

    def unmark(self, chief): pass

    def _anchor(self, chief, peers):
        """(block, direction) to split for the next worker, or None when the Chief has no worker window yet."""
        home = block(chief).get('window_id')
        for address in reversed(peers):
            try: window = block(address).get('window_id')
            except Missing: continue
            if window in (None, home): continue  # detached, or moved beside the Chief by the user
            layers = rex('window', 'inspect', '-s', address, window, '--json')['layers']
            tiled = [p for layer in layers if layer['kind'] == 'tiled' for p in panes(layer['layout'])]
            if not tiled: continue
            largest, w, h = max(tiled, key=lambda p: p[1] * p[2])
            return largest, 'right' if w >= h else 'below'
        return None

    def open(self, task, worker, launch, peers, save):
        chief, backend = task['backend']['chief']['address'], worker['backend']
        options = ['--json', '--focus=false', '--label', worker['name'], '--env', 'AGENT_ORCH_WORKER=' + worker['name'],
                   '--env', 'PATH=' + os.environ.get('PATH', ''),  # a login shell alone does not find agent-orchestration
                   '-c', launch.cwd, '--', *launch.argv]
        anchor = self._anchor(chief, peers)
        if anchor: made = rex('split', '-s', anchor[0], '-b', anchor[0], '--split=' + anchor[1], *options)
        else: made = rex('run', '-s', chief, *options)
        backend.update(address=made['block_ids'][0])
        save()
        backend.update(pid=child_pid(backend['address']))
        if not anchor:
            try: rex('window', 'rename', '-s', backend['address'], made['window_id'], f'workers {task["id"]}')
            except RuntimeError: pass  # cosmetic
        return 'assigned'

    def send(self, target, text):
        address = target['address']
        # shortcut: paste and key are two calls, so input typed in between is sent along; use the `input` method once Rex has it.
        rex('api', 'call', '-s', address, 'block.event', json.dumps(
            {'block_id': address, 'event': {'type': 'paste', 'payload': {'text': text}}}))
        rex('send-key', '-s', address, '-b', address, target['submit'])

    def _same(self, worker):
        """Whether the recorded block still runs the process it was started with. Raises Missing when it is gone."""
        backend = worker['backend']
        return (block(backend['address']).get('label') == worker['name'] and backend.get('pid') is not None
                and child_pid(backend['address']) == backend['pid'])

    def check(self, task, worker):
        if not self._same(worker): raise ValueError('Worker block runs something else now; stop and inspect')

    def find(self, task, workers):
        """{worker name: what to record} for the workers whose block still runs them."""
        found = {}
        for w in workers:
            if w['backend'].get('pid') is not None:
                try: same = self._same(w)
                except Missing: same = False
                if same: found[w['name']] = {}
                continue
            hits = labelled(w['name'])
            if len(hits) > 1: raise ValueError('Several blocks carry this worker name; stop and inspect')
            if hits and w['backend'].get('address') not in (None, hits[0]):
                raise ValueError('Name now refers to a different block')
            if hits: found[w['name']] = dict(address=hits[0], pid=child_pid(hits[0]))
        return found

    def close(self, task, worker):
        address = worker['backend'].get('address')
        if not address:
            if labelled(worker['name']): raise ValueError('Reconcile uncertain launch before cleanup')
            return 'no block carries this name'
        try: self.check(task, worker)
        except Missing: return 'block already absent'
        rex('block', 'close', '-s', address, address)
        return 'block close acknowledged'

    def check_strays(self, task): pass

    def place_left(self, task): return ''  # Rex closes a window with its last block

    def live_records(self, addresses):
        records = {}
        for address in addresses:
            try: reports = rex('block', 'call', '-s', address, '-b', address, 'program_status').get('records') or [{}]
            except Missing: continue
            status = reports[0]  # the root program; the rest are its children
            records[address] = dict(status={'state': status.get('state') or 'idle', 'kind': status.get('kind'), 'msg': status.get('msg')},
                                    status_ms=epoch_ms(status.get('updated_at')))
        return records
