import argparse
import contextlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path
import tempfile
import unittest
from unittest import mock


SOURCE = (Path(__file__).resolve().parents[1]
          / 'dot_config/agent-packages/herdr-orchestration/scripts/orchestrate.py')
sys.path.insert(0, str((SOURCE).parent))
spec = importlib.util.spec_from_file_location('orchestration_reconcile', SOURCE)
orchestrate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(orchestrate)


class ReconcileLabelsTests(unittest.TestCase):
    def test_finds_live_worker_when_hc_ls_omits_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'tasks/fixture.json'
            path.parent.mkdir()
            task = {
                'id': 'fixture', 'phase': 'planning',
                'backend': {'adapter': 'hc-herdr-app', 'chief': 't5p',
                            'owner': 'owner', 'space': 'sp', 'tab': 'tb'},
                'workers': [
                    {'name': 'old', 'role': 'implementer', 'progress': 'lost',
                     'backend': {'terminal': 't5q'}},
                    {'name': 'resumed', 'role': 'implementer', 'progress': 'lost',
                     'backend': {}},
                ],
            }
            path.write_text(json.dumps(task))
            listing = {'terminals': [{'address': 't65', 'name': 'resumed',
                                      'state': 'live', 'status': 'idle'}]}
            details = {'address': 't65', 'name': 'resumed', 'state': 'live',
                       'labels': {'orchestration.task': 'fixture',
                                  'orchestration.role': 'implementer',
                                  'orchestration.owner': 'owner'}}
            layout = {'spaces': [{'id': 'sp', 'tabs': [
                {'id': 'tb', 'terminals': [{'terminal': 't65', 'pane': 'p65'}]}
            ]}]}

            def call(*argv):
                if argv == ('hc', 'ls', '--json', '--label', 'orchestration.task=fixture'):
                    return listing
                if argv == ('hc', 'get', '--json', 't65'):
                    return details
                if argv == ('herdr-app', 'ls'):
                    return layout
                raise AssertionError(argv)

            with (mock.patch.object(orchestrate, 'ROOT', root),
                  mock.patch.object(orchestrate, 'call', side_effect=call),
                  mock.patch.dict(os.environ, {'HC_TERMINAL_ID': 't5p'}, clear=True),
                  contextlib.redirect_stdout(io.StringIO())):
                orchestrate.run(argparse.Namespace(action='reconcile', task='fixture'))

            result = json.loads(path.read_text())
            self.assertEqual(result['workers'][0]['progress'], 'lost')
            resumed = result['workers'][1]
            self.assertEqual(resumed['backend']['terminal'], 't65')
            self.assertEqual(resumed['backend']['pane'], 'p65')
            self.assertEqual(resumed['progress'], 'delivery-uncertain')

    def test_rejects_mismatched_hc_get_identity(self):
        with mock.patch.object(orchestrate, 'call', return_value={'address': 'other', 'labels': {}}):
            with self.assertRaisesRegex(ValueError, 'identity changed'):
                orchestrate.labels_of({'address': 't65'})


if __name__ == '__main__':
    unittest.main()
