"""Run the documentation strip's offline JavaScript regression tests."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is required")
def test_cloud_strip_privacy():
    result = subprocess.run(
        ["node", "--test", str(Path(__file__).with_suffix(".cjs"))],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
