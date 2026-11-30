"""The routes of the map's links (src/konvolut/web/js/edges.js): a node script checks them on scenes with
fixed coordinates (tests/js/edges_test.mjs). Without node the check is skipped."""
import os
import shutil
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'js', 'edges_test.mjs')


@pytest.mark.skipif(shutil.which('node') is None,
                    reason='node is not installed, so the link routing of the map (web/js/edges.js) is not checked')
def test_link_routes():
    res = subprocess.run(['node', SCRIPT], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr
    assert 'all checks passed' in res.stdout
