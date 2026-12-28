"""Tests for GitHub issue #2439: text IO must not depend on the system locale.

https://github.com/unclecode/crawl4ai/issues/2439

Bug: Chromium diagnostics were decoded with a strict ``bytes.decode()``, the
Windows ``tasklist`` probe decoded its output with the locale codec, and the
URL seeder's cache files were opened with the locale codec. Non-UTF-8 bytes or
a non-UTF-8 locale then raised, or a live browser looked dead.

Expected: diagnostics decode with ``errors="backslashreplace"``, the PID check uses
``psutil.pid_exists`` (no subprocess output to decode), and every seeder cache
file is opened as UTF-8.

No browser and no network: the processes and the Common Crawl client are fakes.
A non-UTF-8 system locale is simulated by giving ``aiofiles.open`` a latin-1
default, so the tests behave the same on Linux, macOS and Windows.
"""

import hashlib
import json
import os
import subprocess
import sys

import aiofiles
import pytest

import crawl4ai.async_url_seeder as seeder_module
import crawl4ai.browser_profiler as profiler_module
from crawl4ai.async_url_seeder import AsyncUrlSeeder
from crawl4ai.browser_manager import ManagedBrowser
from crawl4ai.browser_profiler import BrowserProfiler

# Bytes that are not valid UTF-8 (GBK "语言", as Chromium may print on a
# Chinese Windows console).
NON_UTF8 = b"\xd3\xef\xd1\xd4"
NON_ASCII_URL = "https://例え.jp/パス/一覧"


# ── Browser startup diagnostics (browser_manager.ManagedBrowser) ─────────


class _RecordingLogger:
    def __init__(self):
        self.errors = []

    def error(self, message="", tag="", params=None, **kwargs):
        self.errors.append((message, params or {}))

    def info(self, *args, **kwargs):
        pass


class _DeadProcess:
    """A browser process that exited at once and printed non-UTF-8 text."""

    returncode = 1

    def poll(self):
        return 1

    def communicate(self, timeout=None):
        return b"", NON_UTF8


def _managed_browser(process):
    browser = ManagedBrowser.__new__(ManagedBrowser)
    browser.browser_process = process
    browser.logger = _RecordingLogger()
    browser.shutting_down = False
    return browser


@pytest.mark.asyncio
async def test_startup_check_does_not_raise_on_non_utf8_output():
    browser = _managed_browser(_DeadProcess())
    await browser._initial_startup_check()  # raised UnicodeDecodeError before


@pytest.mark.asyncio
async def test_startup_check_logs_the_browser_stderr():
    browser = _managed_browser(_DeadProcess())
    try:
        await browser._initial_startup_check()
    except UnicodeDecodeError:
        pass
    stderr = [p.get("stderr") for _, p in browser.logger.errors]
    assert stderr == ["\\xd3\\xef\\xd1\\xd4"], stderr


@pytest.mark.asyncio
async def test_monitor_cleans_up_after_a_crash_with_non_utf8_output():
    class _Stream:
        def read(self):
            return NON_UTF8

    class _CrashedProcess(_DeadProcess):
        stdout = _Stream()
        stderr = _Stream()

    browser = _managed_browser(_CrashedProcess())
    cleaned = []

    async def fake_cleanup():
        cleaned.append(True)

    browser.cleanup = fake_cleanup
    await browser._monitor_browser_process()
    # Before the fix the decode error was caught as "Error monitoring browser
    # process" and cleanup() was never called.
    assert cleaned == [True]


# ── PID check (browser_profiler.BrowserProfiler._is_browser_running) ─────


def _profiler():
    return BrowserProfiler.__new__(BrowserProfiler)


def test_own_process_is_running():
    assert _profiler()._is_browser_running(os.getpid()) is True


def test_exited_process_is_not_running():
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()  # exited and reaped: the PID is free
    assert _profiler()._is_browser_running(child.pid) is False


@pytest.mark.parametrize("pid", [None, 0, -5])
def test_missing_pid_is_not_running(pid):
    assert _profiler()._is_browser_running(pid) is False


@pytest.mark.skipif(sys.platform == "win32", reason="PID 1 is init on Unix only")
def test_process_of_another_user_is_running():
    # PID 1 always exists. When it belongs to another user (root, and the tests
    # do not run as root), os.kill(1, 0) raised PermissionError, which the old
    # code read as "not running". As root this passes on both versions.
    assert _profiler()._is_browser_running(1) is True


def test_windows_check_survives_tasklist_output_in_another_codepage(monkeypatch):
    """Simulated Windows (not run on Windows): tasklist prints in the console
    codepage (GBK here). Under UTF-8 mode (the default from Python 3.15) a
    text-mode read of it raised UnicodeDecodeError, a ValueError that escaped
    the except tuple, so a live browser could not be checked."""
    pid = os.getpid()
    calls = []

    def tasklist_in_utf8_mode(args, **kwargs):
        calls.append(args)
        raw = f"chrome.exe {pid} Console ".encode("ascii") + NON_UTF8
        if kwargs.get("text") or kwargs.get("encoding"):
            stdout = raw.decode(
                kwargs.get("encoding") or "utf-8", kwargs.get("errors") or "strict"
            )
        else:
            stdout = raw
        return subprocess.CompletedProcess(args, 0, stdout=stdout)

    monkeypatch.setattr(profiler_module.sys, "platform", "win32")
    monkeypatch.setattr(profiler_module.subprocess, "run", tasklist_in_utf8_mode)
    assert _profiler()._is_browser_running(os.getpid()) is True
    assert calls == []  # psutil, no tasklist output to decode


# ── URL seeder caches (async_url_seeder.AsyncUrlSeeder) ──────────────────


class _FakeResponse:
    def __init__(self, lines):
        self._lines = lines

    def raise_for_status(self):
        pass

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class _FakeStream:
    def __init__(self, lines):
        self._lines = lines

    async def __aenter__(self):
        return _FakeResponse(self._lines)

    async def __aexit__(self, *exc):
        return False


class _FakeCommonCrawl:
    """Answers the Common Crawl index query with fixed JSON lines."""

    def __init__(self, urls):
        self._lines = [json.dumps({"url": u}) for u in urls]
        self.requests = []

    def stream(self, method, url):
        self.requests.append(url)
        return _FakeStream(self._lines)


def _seeder(tmp_path, urls=()):
    seeder = AsyncUrlSeeder(
        client=_FakeCommonCrawl(urls),
        base_directory=tmp_path,
        cache_root=tmp_path / "url_seeder",
    )
    seeder.index_id = "CC-MAIN-2026-01"
    return seeder


@pytest.fixture
def latin1_locale(monkeypatch):
    """Simulate a non-UTF-8 system locale: a text open() without an encoding
    uses latin-1, as it would under a cp1252 or ISO-8859-1 locale."""
    real_open = aiofiles.open
    calls = []

    def locale_open(file, mode="r", *args, **kwargs):
        calls.append(kwargs.get("encoding"))
        if "b" not in mode and kwargs.get("encoding") is None:
            kwargs["encoding"] = "latin-1"
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(seeder_module.aiofiles, "open", locale_open)
    return calls


@pytest.mark.asyncio
async def test_cc_cache_write_keeps_non_ascii_urls(tmp_path, latin1_locale):
    seeder = _seeder(tmp_path, [NON_ASCII_URL, "https://example.com/plain"])
    got = [u async for u in seeder._from_cc("example.jp", "*", False)]
    assert got == [NON_ASCII_URL, "https://example.com/plain"]


@pytest.mark.asyncio
async def test_cc_cache_file_is_utf8(tmp_path, latin1_locale):
    seeder = _seeder(tmp_path, [NON_ASCII_URL])
    try:
        [u async for u in seeder._from_cc("example.jp", "*", False)]
    except UnicodeEncodeError:
        pass
    cache_file = next(seeder.cache_dir.glob("*.jsonl"))
    data = cache_file.read_bytes().replace(b"\r\n", b"\n")  # Windows line ends
    assert data == (NON_ASCII_URL + "\n").encode("utf-8")


@pytest.mark.asyncio
async def test_cc_cache_read_back_keeps_non_ascii_urls(tmp_path, latin1_locale):
    seeder = _seeder(tmp_path, ["https://never.fetched/"])
    # A UTF-8 cache file from an earlier run (same name _from_cc uses).
    digest = hashlib.md5(b"*").hexdigest()[:8]
    cache_file = seeder.cache_dir / f"CC-MAIN-2026-01_example.jp_{digest}.utf8.jsonl"
    cache_file.write_bytes((NON_ASCII_URL + "\n").encode("utf-8"))
    got = [u async for u in seeder._from_cc("example.jp", "*", False)]
    assert seeder.client.requests == []  # served from the cache
    assert got == [NON_ASCII_URL]


@pytest.mark.asyncio
async def test_cc_cache_utf8_with_windows_line_ends_is_kept(tmp_path):
    seeder = _seeder(tmp_path, ["https://never.fetched/"])
    digest = hashlib.md5(b"*").hexdigest()[:8]
    cache_file = seeder.cache_dir / f"CC-MAIN-2026-01_example.fr_{digest}.utf8.jsonl"
    cache_file.write_bytes("https://example.fr/café\r\n".encode("utf-8"))
    got = [u async for u in seeder._from_cc("example.fr", "*", False)]
    assert seeder.client.requests == []
    assert got == ["https://example.fr/café"]


@pytest.mark.asyncio
async def test_cc_cache_of_an_older_version_is_fetched_again(tmp_path):
    """Older versions wrote the cache in the locale codec (cp1252 here) under
    the plain .jsonl name. It is not read (it would raise as UTF-8): the URLs
    are fetched again into the new UTF-8 file."""
    seeder = _seeder(tmp_path, ["https://example.fr/café", "https://example.fr/b"])
    digest = hashlib.md5(b"*").hexdigest()[:8]
    old_file = seeder.cache_dir / f"CC-MAIN-2026-01_example.fr_{digest}.jsonl"
    old_file.write_bytes("https://example.fr/café\r\n".encode("cp1252"))
    got = [u async for u in seeder._from_cc("example.fr", "*", False)]
    assert len(seeder.client.requests) == 1
    assert got == ["https://example.fr/café", "https://example.fr/b"]


@pytest.mark.asyncio
async def test_cc_cache_of_an_older_version_is_replaced_by_a_utf8_file(tmp_path):
    seeder = _seeder(tmp_path, ["https://example.fr/café"])
    digest = hashlib.md5(b"*").hexdigest()[:8]
    old_file = seeder.cache_dir / f"CC-MAIN-2026-01_example.fr_{digest}.jsonl"
    old_file.write_bytes("https://example.fr/café\r\n".encode("cp1252"))
    [u async for u in seeder._from_cc("example.fr", "*", False)]
    assert not old_file.exists()
    new_file = seeder.cache_dir / f"CC-MAIN-2026-01_example.fr_{digest}.utf8.jsonl"
    assert new_file.read_bytes().decode("utf-8").split() == ["https://example.fr/café"]
    # Second run: served from the new file, no request.
    seeder.client.requests.clear()
    again = [u async for u in seeder._from_cc("example.fr", "*", False)]
    assert seeder.client.requests == []
    assert again == ["https://example.fr/café"]


@pytest.mark.asyncio
async def test_head_cache_round_trip(tmp_path, latin1_locale):
    seeder = _seeder(tmp_path)
    entry = {
        "url": NON_ASCII_URL,
        "status": "valid",
        "head_data": {"title": "Café 東京"},
    }
    await seeder._cache_set("head", NON_ASCII_URL, entry)
    assert await seeder._cache_get("head", NON_ASCII_URL) == entry


@pytest.mark.asyncio
async def test_head_cache_opens_files_as_utf8(tmp_path, latin1_locale):
    """Hardening (maintainer review of #2440): json.dumps escapes non-ASCII
    today, so the files are ASCII; pin UTF-8 so they stay locale-independent."""
    seeder = _seeder(tmp_path)
    await seeder._cache_set("head", "https://example.com/", {"url": "x"})
    await seeder._cache_get("head", "https://example.com/")
    assert latin1_locale == ["utf-8", "utf-8"]
