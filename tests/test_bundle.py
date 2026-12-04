"""The Plotly Cloud bundle still builds and imports.

scripts/bundle_plotly.py flattens the package to plain modules at the bundle's
root, rewriting `from earthquake_dashboard.x import` to `from x import`, and
refuses a file in which the package's name survives that rewrite, even in a
comment. It then imports the flattened app the way the platform will. A relative
import (`from .spec import`) is not rewritten and fails there; a module added to
the package can bring either in, and only building the bundle shows it.
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def test_the_bundle_builds_and_its_app_imports(tmp_path):
    built = subprocess.run(
        [sys.executable, str(REPO / 'scripts' / 'bundle_plotly.py'), '--out', str(tmp_path / 'bundle')],
        cwd=REPO, capture_output=True, text=True, timeout=300)
    assert built.returncode == 0, (built.stdout + built.stderr)[-2000:]
    assert (tmp_path / 'bundle' / 'export.py').is_file()
