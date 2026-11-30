"""The order of card items on the page, newest first (src/konvolut/web/js/order.js): a node script checks it with
timed stamps, dates alone, missing and equal stamps (tests/js/order_test.mjs). Without node the check is skipped."""
import os
import shutil
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'js', 'order_test.mjs')


@pytest.mark.skipif(shutil.which('node') is None,
                    reason='node is not installed, so the order of card items (web/js/order.js) is not checked')
def test_newest_first():
    res = subprocess.run(['node', SCRIPT], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
    assert 'all checks passed' in res.stdout
