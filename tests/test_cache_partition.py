"""
The result cache is split by browser_context_partition, like the browser
contexts. On the Docker server the partition is the caller's JWT sub, so one
caller's signed-in page is never served to another caller from the cache.
Runs offline against a temporary cache.
"""
import pytest
import pytest_asyncio

from crawl4ai.async_database import async_db_manager
from crawl4ai.browser_manager import browser_context_partition
from crawl4ai.models import CrawlResult
from crawl4ai.utils import ensure_content_dirs

URL = "http://site.test/account"


@pytest_asyncio.fixture
async def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(async_db_manager, "db_path", str(tmp_path / "crawl4ai.db"))
    monkeypatch.setattr(async_db_manager, "content_paths", ensure_content_dirs(str(tmp_path)))
    monkeypatch.setattr(async_db_manager.version_manager, "needs_update", lambda: False)
    await async_db_manager.ainit_db()
    await async_db_manager.update_db_schema()
    yield async_db_manager
    await async_db_manager.cleanup()


async def as_partition(partition, coro_fn):
    token = browser_context_partition.set(partition)
    try:
        return await coro_fn()
    finally:
        browser_context_partition.reset(token)


def page(text):
    return CrawlResult(url=URL, html=f"<p>{text}</p>", success=True, markdown=text,
                       response_headers={"etag": f'"{text}"'})


@pytest.mark.asyncio
async def test_other_partition_cannot_read_entry(cache):
    await as_partition("victim", lambda: cache.acache_url(page("secret")))

    assert await as_partition("attacker", lambda: cache.aget_cached_url(URL)) is None
    assert await as_partition("attacker", lambda: cache.aget_cache_metadata(URL)) is None
    assert await cache.aget_cached_url(URL) is None

    own = await as_partition("victim", lambda: cache.aget_cached_url(URL))
    assert own.url == URL and "secret" in own.html
    meta = await as_partition("victim", lambda: cache.aget_cache_metadata(URL))
    assert meta["url"] == URL


@pytest.mark.asyncio
async def test_other_partition_cannot_overwrite_entry(cache):
    await as_partition("victim", lambda: cache.acache_url(page("secret")))
    await as_partition("attacker", lambda: cache.acache_url(page("please sign in")))
    await as_partition("attacker", lambda: cache.aupdate_cache_metadata(URL, etag='"forged"'))

    own = await as_partition("victim", lambda: cache.aget_cached_url(URL))
    assert "secret" in own.html
    meta = await as_partition("victim", lambda: cache.aget_cache_metadata(URL))
    assert meta["etag"] == '"secret"'


@pytest.mark.asyncio
async def test_no_partition_keeps_plain_url_key(cache):
    await cache.acache_url(page("public"))

    got = await cache.aget_cached_url(URL)
    assert got.url == URL and "public" in got.html
