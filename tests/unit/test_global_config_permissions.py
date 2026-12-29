"""global.yml stores API tokens, so saving it must keep it owner-only.

Both writers (the main CLI and the cloud CLI) used a plain open(), which
creates the file with the process umask -- typically 0644, world-readable
on a shared machine -- and left a pre-existing 0644 file untouched.
"""

import os
import stat
from pathlib import Path

import pytest
import yaml

import crawl4ai.cli as main_cli
import crawl4ai.cloud.cli as cloud_cli

pytestmark = pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")


@pytest.mark.parametrize("save", [main_cli.save_global_config, cloud_cli.save_global_config])
def test_save_global_config_is_owner_only(monkeypatch, tmp_path, save):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    old_umask = os.umask(0o022)
    try:
        save({"CLOUD_API_KEY": "dummy-token"})
    finally:
        os.umask(old_umask)

    config_file = tmp_path / ".crawl4ai" / "global.yml"
    assert stat.S_IMODE(config_file.stat().st_mode) == 0o600
    assert yaml.safe_load(config_file.read_text(encoding="utf-8")) == {
        "CLOUD_API_KEY": "dummy-token"
    }


@pytest.mark.parametrize("save", [main_cli.save_global_config, cloud_cli.save_global_config])
def test_save_global_config_tightens_existing_file(monkeypatch, tmp_path, save):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    config_file = tmp_path / ".crawl4ai" / "global.yml"
    config_file.parent.mkdir(parents=True)
    config_file.write_text("CLOUD_API_KEY: old\n", encoding="utf-8")
    config_file.chmod(0o644)

    save({"CLOUD_API_KEY": "dummy-token"})

    assert stat.S_IMODE(config_file.stat().st_mode) == 0o600
