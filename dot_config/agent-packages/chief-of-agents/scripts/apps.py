"""The terminal apps the orchestration runs in, by the name the ledger records."""
from pathlib import Path
import subprocess
import sys

for package in ('herdr-orchestration', 'rex-orchestration'):
    sys.path.append(str(Path(__file__).resolve().parents[2] / package / 'scripts'))
import herdr_adapter  # noqa: E402
import rex_adapter  # noqa: E402

APPS = {app.NAME: app for app in (herdr_adapter.Hc(), herdr_adapter.Tui(), rex_adapter.Rex())}
CURRENT_APP = Path.home() / '.config/agent-orchestration/current-app.sh'


def current_app():
    """(app, address) of the terminal this process runs in."""
    result = subprocess.run(['sh', str(CURRENT_APP)], capture_output=True, text=True, timeout=10)
    if result.returncode: raise ValueError(result.stderr.strip() or 'current-app.sh failed')
    app, address = result.stdout.split()
    return app, address
