"""Herdr terminal operations for agent-orchestration: hc with herdr-app, and herdr-tui."""
import json
import os
import platform
import shlex
import subprocess


def call(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=45)
    if result.returncode:
        if any(text in result.stdout + result.stderr for text in ('Operation not permitted', 'Permission denied')):
            raise RuntimeError(f'{args[0]} {args[1]} was denied access to Herdr state or its socket; '
                               'request escalation for this exact command and wait for the user')
        raise RuntimeError(f'{args[0]} {args[1]} failed; inspect locally (output withheld)')
    data = json.loads(result.stdout)
    if isinstance(data, dict) and 'error' in data:
        raise RuntimeError(f'{args[0]} returned an error')
    return data


def tui_call(*args, quiet=False):
    """Call the local Herdr CLI. Never wait for an agent turn for push delivery.

    quiet: pane run/send-text/send-keys print nothing on success; the exit code is the result."""
    result = subprocess.run(['herdr', *args], capture_output=True, text=True, timeout=45)
    if result.returncode:
        detail = result.stderr.strip().splitlines()[-1][:240] if result.stderr.strip() else 'no diagnostic output'
        raise RuntimeError(f'herdr {args[0]} failed (exit {result.returncode}): {detail}')
    if quiet and not result.stdout.strip(): return {}
    try: data = json.loads(result.stdout)
    except json.JSONDecodeError: raise RuntimeError('Herdr returned no JSON result; state is uncertain')
    if isinstance(data, dict) and data.get('error'): raise RuntimeError('Herdr returned an error')
    return data


def tui_result(data):
    return data.get('result', data) if isinstance(data, dict) else {}


def tui_list(data, key):
    result = tui_result(data)
    value = result.get(key, result.get('items', []))
    return value if isinstance(value, list) else []


class AppCoreMissing(ValueError):
    """herdr-app lists no space of this hc core (WSL core not connected to the app)."""


def app_machine(layout):
    """The herdr-app machine name of this hc core: None when the app runs on this host.

    On WSL the app runs on Windows and shows this core as a remote machine whose
    IDs carry a '<machine>/' prefix that hc itself never uses."""
    if 'microsoft' not in platform.release().lower(): return None
    if os.environ.get('HERDR_APP_MACHINE'): return os.environ['HERDR_APP_MACHINE']
    names = {s.get('machine') for s in layout['spaces'] if s.get('machine')}
    if not names: raise AppCoreMissing('herdr-app is not showing this hc core: no machine-tagged space is listed; connect this WSL core in herdr-app')
    if len(names) != 1: raise ValueError('Set HERDR_APP_MACHINE to the herdr-app machine name of this hc core')
    return names.pop()


def app_layout():
    """herdr-app ls limited to this core's spaces, with IDs in hc's own (unprefixed) form."""
    layout = call('herdr-app', 'ls')
    machine = app_machine(layout)
    cut = (lambda v: v[len(machine) + 1:] if v and v.startswith(machine + '/') else v) if machine else (lambda v: v)
    spaces = []
    for space in layout['spaces']:
        if space.get('machine') != machine: continue
        tabs = [dict(tab, id=cut(tab['id']), terminals=[dict(t, pane=cut(t['pane']), terminal=cut(t['terminal']))
                                                          for t in tab['terminals']])
                for tab in space['tabs']]
        spaces.append(dict(space, id=cut(space['id']), tabs=tabs))
    return dict(layout, spaces=spaces, machine=machine)


def app_ref(value):
    """An hc ID in the form herdr-app commands expect."""
    machine = app_machine(call('herdr-app', 'ls'))
    return f'{machine}/{value}' if machine else value


def locations():
    """{terminal: [its space, tab and pane]}"""
    found = {}
    for space in app_layout()['spaces']:
        for tab in space['tabs']:
            for t in tab['terminals']:
                found.setdefault(t['terminal'], []).append(dict(space=space['id'], tab=tab['id'], pane=t['pane']))
    return found


def labels_of(rec):
    # hc ls omits labels, including when --label filters the terminal list; hc get returns them.
    if 'labels' in rec: return rec['labels']
    full = call('hc', 'get', '--json', rec['address'])
    if full.get('address') != rec['address']:
        raise ValueError('Terminal identity changed while reading labels')
    return full.get('labels', {})


def rename_pane(pane, name):
    # A name is cosmetic; an empty one resets it. Never block enrollment or cleanup on it.
    try: call('herdr-app', 'do', 'pane.rename', json.dumps({'pane': app_ref(pane), 'name': name}))
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired): pass


def place_of(task, app):
    return task['backend'].setdefault('places', {}).setdefault(app, {})


class Hc:
    NAME = 'hc-herdr-app'
    LIVE_STATUS = POPUP = True
    # (validation.json key suffixes, required checks, versions recorded beside the harness)
    VALIDATION = (('',), ('osc_startup', 'osc_working', 'osc_permission', 'osc_stop', 'resume', 'compact',
                          'ordinary_session_noop', 'focus', 'cleanup', 'notification_recovery'), ('hc', 'herdr-app'))

    def own(self, address):
        """What the ledger records of the Chief's own terminal."""
        if call('hc', 'get', '--json', address).get('labels', {}).get('orchestration.role') not in (None, 'chief'):
            raise ValueError('Workers cannot delegate')
        matches = locations().get(address, [])
        if len(matches) != 1: raise ValueError('Chief must have exactly one existing app pane')
        return matches[0]

    def mark(self, chief, task_id):
        call('hc', 'label', '--json', chief['address'], 'orchestration.role=chief')
        rename_pane(chief['pane'], f'chief-{task_id}')

    def unmark(self, chief):
        if chief.get('pane'): rename_pane(chief['pane'], '')

    def open(self, task, worker, launch, peers, save):
        backend, chief = worker['backend'], task['backend']['chief']
        place = place_of(task, self.NAME)
        if not place: place.update(space=chief['space'], tab='tb-orch-' + task['backend']['owner'])
        argv = ['hc', 'run', '--json', '--bg', '--name', worker['name'], '--cwd', launch.cwd,
                '--parent', chief['address'], '--outlive-parent',
                '--label', 'orchestration.task=' + task['id'],
                '--label', 'orchestration.role=' + worker['role'],
                '--label', 'orchestration.owner=' + task['backend']['owner']]
        if not launch.popup:
            argv += ['--label', 'herdr.space=' + place['space'], '--label', 'herdr.tab=' + place['tab']]
        if backend['sandboxed']:
            # Template first messages need hc's readiness detection, which sees only `env`
            # for sbx (pre-check 0.8); pass the instruction as an argument instead.
            reply = call(*argv, 'env', 'PATH=' + os.environ.get('PATH', ''), *launch.argv)
            reply['first_message'] = {'sent': True, 'via': 'agent argument'}
        else: reply = call(*argv, f'orch-{launch.harness}-{worker["role"]}', launch.text)
        backend.update(address=reply['address'], popup=launch.popup, first_message=reply.get('first_message'))
        save()
        if launch.popup: call('herdr-app', 'do', 'terminal.peek', json.dumps({'terminal': app_ref(reply['address'])}))
        return 'assigned' if (reply.get('first_message') or {}).get('sent') is True else 'delivery-uncertain'

    def send(self, target, text):
        call('hc', 'send', '--json', target['address'], text)
        # hc presses the submit key only in terminals started from a template that sets it, and Enter elsewhere.
        if target.get('submit', 'enter') != 'enter' and not (
                call('hc', 'get', '--json', target['address']).get('template') or '').startswith('orch-claude-'):
            call('hc', 'keys', '--json', target['address'], target['submit'])

    def check(self, task, worker):
        """Raise unless the recorded terminal still carries this task's ownership labels."""
        address = worker['backend']['address']
        rec = call('hc', 'get', '--json', address)
        labels = rec.get('labels', {})
        if (rec['address'] != address or labels.get('orchestration.task') != task['id']
                or labels.get('orchestration.role') != worker['role']
                or labels.get('orchestration.owner') != task['backend']['owner']):
            raise ValueError('Worker ownership changed; stop and inspect')
        return rec

    def _owned(self, task, *flags):
        found = call('hc', 'ls', '--json', *flags, '--label', 'orchestration.task=' + task['id'])['terminals']
        return [(r, labels) for r in found for labels in [labels_of(r)]
                if labels.get('orchestration.owner') == task['backend']['owner']]

    def find(self, task, workers):
        """{worker name: what to record} for the workers whose terminal is live."""
        live, places, found = self._owned(task), locations(), {}
        for w in workers:
            hits = [r for r, labels in live if r.get('name') == w['name'] and labels.get('orchestration.role') == w['role']]
            if len(hits) != 1: continue
            address = hits[0]['address']
            if w['backend'].get('address') not in (None, address): raise ValueError('Name now refers to a different terminal')
            found[w['name']] = dict(address=address, observed_status=hits[0].get('status'),
                                    first_message=hits[0].get('first_message'), **places.get(address, [{}])[-1])
        return found

    def close(self, task, worker):
        """End the worker's terminal; app reconciliation removes its pane. Returns what happened.

        Never tab.close: app ls omits nonterminal mod panes."""
        address = worker['backend'].get('address')
        found = call('hc', 'ls', '--json', '--all', '--label', 'orchestration.task=' + task['id'])['terminals']
        if not any(r['address'] == address or r.get('name') == worker['name'] for r in found):
            return 'Absent from hc ls --all; no terminal action'
        if not address: raise ValueError('Reconcile uncertain launch before cleanup')
        if self.check(task, worker)['state'] == 'live':
            call('hc', 'keep', '--json', address, '--off')
            call('hc', 'kill', '--json', address)
        return 'terminal ended'

    def check_strays(self, task):
        known = {w['name'] for w in task['workers']}
        if any(r.get('name') not in known for r, _ in self._owned(task, '--all')):
            raise ValueError('Unrecorded owned terminal; reconcile manually before cleanup')

    def place_left(self, task):
        """Why the task tab is not confirmed gone; empty when it is.

        app ls enumerates tabs but omits mod panes, so an empty tab is never inferred from terminals=[]."""
        place = place_of(task, self.NAME)
        if not place: return ''
        if call('herdr-app', 'status')['errors']: raise ValueError('App reports errors; cleanup remains pending')
        try: spaces = app_layout()['spaces']
        except AppCoreMissing: spaces = []  # the original space cannot be seen, so removal stays unconfirmed
        if sum(space['id'] == place['space'] for space in spaces) != 1:
            return 'Pending: original space unavailable; cannot confirm tab removal'
        if any(tab['id'] == place['tab'] for space in spaces for tab in space['tabs']):
            return ('Pending: tab still exists; CLI cannot prove absence of unrelated/mod panes. Inspect UI before manual '
                    'tab.close --id; retry close afterward.')
        return ''

    def live_records(self, addresses):
        """Full records of the live terminals among addresses. hc ls omits when the status last changed."""
        live = {t['address'] for t in call('hc', 'ls', '--json')['terminals']}
        records = {}
        for address in addresses & live:
            try: records[address] = call('hc', 'get', '--json', address)
            except RuntimeError: pass  # ended since the listing
        return records


class Tui:
    NAME = 'herdr-tui'
    LIVE_STATUS = POPUP = False
    VALIDATION = (('-herdr-tui', ''), ('resume', 'compact', 'ordinary_session_noop', 'focus', 'cleanup',
                                       'notification_recovery'), ('herdr-tui',))

    def own(self, address):
        tab, workspace = os.environ.get('HERDR_TAB_ID'), os.environ.get('HERDR_WORKSPACE_ID')
        if not tab or not workspace: raise ValueError('Herdr pane, tab, and workspace identity are required')
        result = tui_result(tui_call('pane', 'current', '--current'))
        item = result.get('pane', result.get('current', result))
        if item.get('pane_id', item.get('id')) != address or item.get('tab_id', result.get('tab_id')) not in (None, tab):
            raise ValueError('Herdr caller context does not match the current pane')
        agents = [a for a in tui_list(tui_call('agent', 'list'), 'agents') if a.get('pane_id') == address]
        if len(agents) != 1: raise ValueError('Chief must be a recognized Herdr agent')
        return dict(workspace=workspace, tab=tab, agent=agents[0].get('name'), terminal_id=agents[0].get('terminal_id'),
                    agent_session=agents[0].get('agent_session', {}).get('value'))

    def mark(self, chief, task_id): pass  # the session hook names the agent

    def unmark(self, chief): pass

    def _panes(self, place):
        return tui_list(tui_call('pane', 'list', '--workspace', place['workspace']), 'panes')

    def _place(self, task, save):
        """The task's tab. Its label is saved first: creation can time out after Herdr has applied it."""
        place = place_of(task, self.NAME)
        if place.get('tab'): return place
        if not place:
            place.update(workspace=task['backend']['chief']['workspace'],
                         label=f'orch-{task["id"]}-{task["backend"]["owner"][:8]}')
            save()
        hits = [t for t in tui_list(tui_call('tab', 'list', '--workspace', place['workspace']), 'tabs')
                if t.get('label') == place['label']]
        if len(hits) > 1: raise ValueError('Multiple tabs match the persisted creation intent')
        if hits:
            tab = hits[0].get('tab_id')
            roots = [p.get('pane_id') for p in self._panes(place) if p.get('tab_id') == tab]
            if len(roots) != 1: raise ValueError('Cannot uniquely reconcile task tab root pane')
            root = roots[0]
        else:
            made = tui_result(tui_call('tab', 'create', '--workspace', place['workspace'], '--cwd', task['cwd'],
                                       '--label', place['label'], '--no-focus'))
            tab, root = made.get('tab', {}).get('tab_id'), made.get('root_pane', {}).get('pane_id')
            if not tab or not root: raise ValueError('Herdr did not return the created task tab and pane IDs')
        place.update(tab=tab, root_pane=root)
        save()
        return place

    def open(self, task, worker, launch, peers, save):
        backend = worker['backend']
        place = self._place(task, save)
        prior = [w for w in task['workers'] if w is not worker and w['backend'].get('app') == self.NAME and w['backend'].get('address')]
        pane = place['root_pane']
        if prior:
            self.check(task, prior[-1])
            pane = tui_result(tui_call('pane', 'split', '--pane', prior[-1]['backend']['address'], '--direction', 'right',
                                       '--cwd', task['cwd'], '--no-focus')).get('pane', {}).get('pane_id')
        if not pane: raise ValueError('Herdr did not return a worker pane ID')
        backend.update(address=pane, tab=place['tab'], workspace=place['workspace'])
        save()
        if backend['sandboxed']:
            tui_call('pane', 'run', pane, shlex.join(['cd', launch.cwd]) + ' && ' + shlex.join(launch.argv), quiet=True)
        else:
            tui_call('agent', 'start', worker['name'], '--kind', launch.harness, '--pane', pane, '--', *launch.agent_args)
            self.send(backend, launch.text)
        return 'delivery-submitted-unconfirmed'

    def send(self, target, text):
        key = target.get('submit', 'enter')
        # Herdr neither names nor prompts a pane running sbx (pre-check 0.6), and agent prompt always presses Enter.
        if target.get('sandboxed') or key != 'enter':
            tui_call('pane', 'send-text', target['address'], text, quiet=True)
            tui_call('pane', 'send-keys', target['address'], key, quiet=True)
        else: tui_call('agent', 'prompt', target['address'], text)

    def check(self, task, worker):
        """Raise unless the recorded pane is still in its tab, with the expected agent when Herdr can name it."""
        backend = worker['backend']
        pane = backend.get('address')
        if not pane: raise ValueError('Missing/unsafe recorded worker pane')
        rec = tui_result(tui_call('pane', 'get', pane))
        rec = rec.get('pane', rec)
        if rec.get('pane_id', rec.get('id')) != pane or rec.get('tab_id') != backend['tab']:
            raise ValueError('Worker pane moved or identity changed; stop and inspect')
        if not backend.get('sandboxed'):
            agents = tui_list(tui_call('agent', 'list'), 'agents')
            if sum(a.get('pane_id') == pane and a.get('name') == worker['name'] for a in agents) != 1:
                raise ValueError('Worker agent identity changed; stop and inspect')
        return rec

    def find(self, task, workers):
        place, found = place_of(task, self.NAME), {}
        if not place: return found
        live = {p.get('pane_id') for p in self._panes(place)}
        agents = {a.get('pane_id'): a for a in tui_list(tui_call('agent', 'list'), 'agents')}
        for w in workers:
            pane = w['backend'].get('address')
            if pane not in live or not (w['backend'].get('sandboxed') or pane in agents): continue
            self.check(task, w)
            found[w['name']] = dict(observed_status=agents.get(pane, {}).get('state'))
        return found

    def close(self, task, worker):
        pane = worker['backend'].get('address')
        if not pane:
            if worker['progress'] != 'lost': raise ValueError('Reconcile uncertain worker before cleanup')
            return 'no pane was recorded'
        if pane not in {p.get('pane_id', p.get('id')) for p in self._panes(place_of(task, self.NAME))}:
            return 'pane already absent'
        self.check(task, worker)
        tui_call('pane', 'close', pane)
        return 'pane close acknowledged'

    def check_strays(self, task): pass

    def place_left(self, task):
        place = place_of(task, self.NAME)
        if not place: return ''
        tabs = lambda: tui_list(tui_call('tab', 'list', '--workspace', place['workspace']), 'tabs')
        if not place.get('tab'):
            if any(t.get('label') == place['label'] for t in tabs()):
                return 'Pending: a task tab exists whose creation was never confirmed; inspect it before closing'
            return ''
        if any(p.get('tab_id') == place['tab'] for p in self._panes(place)):
            return 'Pending: task tab still contains panes; inspect ownership before closing'
        if any(t.get('tab_id') == place['tab'] for t in tabs()):
            tui_call('tab', 'close', place['tab'])
            if any(t.get('tab_id') == place['tab'] for t in tabs()): return 'Pending: Herdr still lists task tab'
        return ''
