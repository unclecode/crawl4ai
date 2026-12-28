"""`crwl cloud profiles upload` must not change the local profile (#2666).

It used to shrink the user's profile in place before uploading, and went on to
upload a half-shrunk profile when shrinking failed. It now uploads a shrunk
copy, and stops if the copy can't be made.
"""

import io
import shutil
import tarfile
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from crawl4ai.browser_profiler import ShrinkLevel, copy_shrunk_profile, shrink_profile
from crawl4ai.cloud import cli


@pytest.fixture
def profile(tmp_path):
    p = tmp_path / "my_profile"
    (p / "Default" / "Cache").mkdir(parents=True)
    (p / "Default" / "Cache" / "data_0").write_bytes(b"x" * 1000)
    (p / "Default" / "Cookies").write_text("cookies")
    (p / "Default" / "History").write_text("history")
    (p / "Local State").write_text("{}")
    return p


def _files(root):
    return sorted(str(f.relative_to(root)) for f in root.rglob("*"))


@pytest.fixture
def upload(monkeypatch, profile):
    sent = []

    def post(url, files, **kwargs):
        name, f, _ = files["file"]
        with tarfile.open(fileobj=io.BytesIO(f.read()), mode="r:gz") as tar:
            sent.append(sorted(tar.getnames()))
        return SimpleNamespace(status_code=200, json=lambda: {"id": "p1"})

    monkeypatch.setattr(cli, "require_auth", lambda: ("key", "https://api.test"))
    monkeypatch.setattr(cli.BrowserProfiler, "get_profile_path", lambda self, name: str(profile))
    monkeypatch.setattr(cli.httpx, "post", post)

    def run(*args):
        return CliRunner().invoke(cli.cloud_cmd, ["profiles", "upload", "my_profile", *args])

    return run, sent


def test_upload_sends_shrunk_copy_and_keeps_local_profile(upload, profile):
    run, sent = upload
    before = _files(profile)

    r = run()

    assert r.exit_code == 0, r.output
    assert _files(profile) == before
    assert sent == [["Default", "Default/Cookies", "Local State"]]


def test_no_shrink_uploads_everything(upload, profile):
    run, sent = upload
    r = run("--no-shrink")
    assert r.exit_code == 0, r.output
    assert "Default/Cache/data_0" in sent[0] and "Default/History" in sent[0]


def test_failed_shrink_stops_the_upload(upload, profile, monkeypatch):
    run, sent = upload

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(cli, "copy_shrunk_profile", fail)
    before = _files(profile)

    r = run()

    assert r.exit_code == 1
    assert "disk full" in r.output
    assert sent == []
    assert _files(profile) == before


@pytest.mark.parametrize("level", list(ShrinkLevel))
@pytest.mark.parametrize("with_default", [True, False])
def test_copy_matches_shrink(tmp_path, level, with_default):
    src = tmp_path / "src"
    data = src / "Default" if with_default else src
    for name in ("Cache/data_0", "Network/Cookies", "Local Storage/leveldb/000.log", "History", "Preferences"):
        (data / name).parent.mkdir(parents=True, exist_ok=True)
        (data / name).write_text(name)
    if with_default:
        (src / "Local State").write_text("{}")

    shrunk = tmp_path / "shrunk"
    shutil.copytree(src, shrunk)
    shrink_profile(str(shrunk), level)
    before = _files(src)

    copy_shrunk_profile(str(src), str(tmp_path / "copy"), level)

    assert _files(tmp_path / "copy") == _files(shrunk)
    assert _files(src) == before
