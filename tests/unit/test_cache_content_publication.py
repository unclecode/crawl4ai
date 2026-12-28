"""Published cache entries must refer to complete content files."""

import asyncio
import os
import stat
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from unittest.mock import patch

import pytest
import pytest_asyncio

from crawl4ai import async_database
from crawl4ai.models import CrawlResult, MarkdownGenerationResult
from crawl4ai.utils import ensure_content_dirs


@pytest_asyncio.fixture
async def manager(tmp_path):
    database = async_database.AsyncDatabaseManager()
    database.db_path = str(tmp_path / "cache.db")
    database.content_paths = ensure_content_dirs(str(tmp_path))
    await database.ainit_db()
    await database.update_db_schema()
    database._initialized = True
    try:
        yield database
    finally:
        await database.cleanup()


class PausedWrite:
    """Deterministically yield after a real file opens, before its first write."""

    def __init__(self, original_open):
        self.original_open = original_open
        self.started = asyncio.Event()
        self.resume = asyncio.Event()
        self.used = False

    @asynccontextmanager
    async def open(self, path, mode="r", *args, **kwargs):
        async with self.original_open(path, mode, *args, **kwargs) as handle:
            if mode != "x" or self.used:
                yield handle
                return
            self.used = True
            parent = self

            class Writer:
                async def write(self, content):
                    parent.started.set()
                    await parent.resume.wait()
                    return await handle.write(content)

            yield Writer()


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel_writer", [False, True])
async def test_cached_document_survives_an_incomplete_writer(manager, cancel_writer):
    html = "<p>完整文档 — synthetic shared content</p>"

    def result(url):
        return CrawlResult(
            url=url,
            html=html,
            success=True,
            markdown=MarkdownGenerationResult(
                raw_markdown="synthetic shared content",
                markdown_with_citations="synthetic shared content",
                references_markdown="",
            ),
        )

    paused = PausedWrite(async_database.aiofiles.open)
    with patch.object(async_database.aiofiles, "open", paused.open):
        first = asyncio.create_task(
            manager.acache_url(result("https://example.com/first"))
        )
        try:
            await asyncio.wait_for(paused.started.wait(), timeout=5)
            if cancel_writer:
                first.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await first

            url = "https://example.com/second"
            await asyncio.wait_for(manager.acache_url(result(url)), timeout=5)
            cached = await manager.aget_cached_url(url)
            assert cached is not None
            assert cached.html == html
        finally:
            paused.resume.set()
            with suppress(asyncio.CancelledError):
                await first
    assert not list(Path(manager.content_paths["html"]).glob(".content-*"))


@pytest.mark.asyncio
@pytest.mark.parametrize("content", ["", "ordinary text", "缓存文档\nwith Unicode"])
async def test_content_round_trip_and_reuse(manager, content):
    first = await manager._store_content(content, "html")
    second = await manager._store_content(content, "html")
    assert first == second
    assert await manager._load_content(second, "html") == (content or None)


@pytest.mark.asyncio
async def test_failed_write_can_be_retried(manager, monkeypatch):
    original_open = async_database.aiofiles.open

    @asynccontextmanager
    async def fail_write(path, mode="r", *args, **kwargs):
        async with original_open(path, mode, *args, **kwargs) as handle:
            if mode != "x":
                yield handle
                return

            class Writer:
                async def write(self, content):
                    raise OSError("synthetic filesystem write failure")

            yield Writer()

    with monkeypatch.context() as failing:
        failing.setattr(async_database.aiofiles, "open", fail_write)
        with pytest.raises(OSError, match="synthetic filesystem write failure"):
            await manager._store_content("retryable content", "html")

    key = await manager._store_content("retryable content", "html")
    assert await manager._load_content(key, "html") == "retryable content"
    assert not list(Path(manager.content_paths["html"]).glob(".content-*"))


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
@pytest.mark.asyncio
async def test_content_file_keeps_the_usual_permissions(manager):
    # mkstemp would create 0600 files; cache files follow the umask like before.
    old_umask = os.umask(0o022)
    try:
        key = await manager._store_content("permission check", "html")
    finally:
        os.umask(old_umask)
    path = Path(manager.content_paths["html"]) / key
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
