"""The words the card shows for who changed an item, when and why, and for a request's state
(src/konvolut/web/js/fates.js): a node script checks them (tests/js/fates_test.mjs). Without node the check is skipped."""
import os
import shutil
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'js', 'fates_test.mjs')


@pytest.mark.skipif(shutil.which('node') is None,
                    reason='node is not installed, so the words of the card items (web/js/fates.js) are not checked')
def test_who_when_why_and_request_words():
    res = subprocess.run(['node', SCRIPT], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
    assert 'all checks passed' in res.stdout
