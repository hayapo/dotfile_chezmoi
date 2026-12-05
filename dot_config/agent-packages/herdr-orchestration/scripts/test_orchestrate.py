#!/usr/bin/env python3
"""Self-checks for orchestrate.py helpers: python3 test_orchestrate.py"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import orchestrate  # noqa: E402

LAYOUT = {'spaces': [
    {'id': 'spWIN', 'machine': None, 'tabs': [
        {'id': 'tbWIN', 'terminals': [{'terminal': 't5', 'pane': 'pWIN'}]}]},
    {'id': 'wsl/spA', 'machine': 'wsl', 'tabs': [
        {'id': 'wsl/tbA', 'terminals': [{'terminal': 'wsl/t5', 'pane': 'wsl/pA'}]}]},
]}


class AppLayout(unittest.TestCase):
    def run_with(self, release, layout=LAYOUT, env=None):
        environ = {k: v for k, v in os.environ.items() if k != 'HERDR_APP_MACHINE'} | (env or {})
        with mock.patch.object(orchestrate, 'call', return_value=layout), \
                mock.patch.object(orchestrate.platform, 'release', return_value=release), \
                mock.patch.dict(os.environ, environ, clear=True):
            return orchestrate.app_layout(), orchestrate.app_ref('t5')

    def test_wsl_keeps_only_this_core_and_strips_prefix(self):
        layout, ref = self.run_with('6.18.58.1-microsoft-standard-WSL2')
        self.assertEqual(list(orchestrate.locations(layout)), [('spA', 'tbA', 'pA', 't5')])
        self.assertEqual(ref, 'wsl/t5')

    def test_host_app_uses_local_spaces_unchanged(self):
        layout, ref = self.run_with('24.1.0')
        self.assertEqual(list(orchestrate.locations(layout)), [('spWIN', 'tbWIN', 'pWIN', 't5')])
        self.assertEqual(ref, 't5')

    def test_wsl_with_several_machines_needs_env(self):
        two = {'spaces': LAYOUT['spaces'] + [{'id': 'vps/spB', 'machine': 'vps', 'tabs': []}]}
        with self.assertRaises(ValueError):
            self.run_with('5.15-microsoft', layout=two)
        layout, _ = self.run_with('5.15-microsoft', layout=two, env={'HERDR_APP_MACHINE': 'wsl'})
        self.assertEqual([s['id'] for s in layout['spaces']], ['spA'])

    def test_wsl_without_core_space_reports_missing_core(self):
        local_only = {'spaces': LAYOUT['spaces'][:1]}
        with self.assertRaisesRegex(orchestrate.AppCoreMissing, 'not showing this hc core'):
            self.run_with('5.15-microsoft', layout=local_only)

    def test_close_keeps_pending_when_core_missing(self):
        task = {'phase': 'awaiting-user', 'backend': {'space': 'spA', 'tab': 'tbA'}}
        with mock.patch.object(orchestrate, 'call', return_value={'spaces': LAYOUT['spaces'][:1]}), \
                mock.patch.object(orchestrate.platform, 'release', return_value='5.15-microsoft'), \
                mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != 'HERDR_APP_MACHINE'}, clear=True):
            orchestrate.app_tab_cleanup(task)
        self.assertEqual(task['phase'], 'awaiting-user')
        self.assertTrue(task['backend']['tab_cleanup'].startswith('Pending: original space unavailable'))


if __name__ == '__main__':
    unittest.main()
