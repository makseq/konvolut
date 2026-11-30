"""The code pieces of card texts, file paths and `code` (src/konvolut/web/js/rich.js): a node script checks them
on fixed texts (tests/js/rich_test.mjs). Without node the check is skipped."""
import os
import shutil
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'js', 'rich_test.mjs')


@pytest.mark.skipif(shutil.which('node') is None,
                    reason='node is not installed, so the code pieces of card texts (web/js/rich.js) are not checked')
def test_code_pieces():
    res = subprocess.run(['node', SCRIPT], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
    assert 'all checks passed' in res.stdout
