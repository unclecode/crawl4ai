import aiosqlite
import pytest
import pytest_asyncio
from aiohttp import web

from crawl4ai import AsyncWebCrawler, CacheMode, CrawlerRunConfig
from crawl4ai import async_database, async_webcrawler
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.models import CrawlResult, MarkdownGenerationResult


@pytest_asyncio.fixture
async def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(async_database, "DB_PATH", str(tmp_path / "crawl4ai.db"))
    manager = async_database.AsyncDatabaseManager(max_retries=1)
    monkeypatch.setattr(manager.version_manager, "needs_update", lambda: False)
    monkeypatch.setattr(async_webcrawler, "async_db_manager", manager)
    await manager.ainit_db()
    await manager.update_db_schema()
    try:
        yield manager
    finally:
        await manager.cleanup()


@pytest.mark.asyncio
async def test_cache_hit_retains_http_status_and_redirect_url(cache):
    requests = []

    async def redirect(request):
        requests.append(request.path)
        raise web.HTTPFound("/document")

    async def document(request):
        requests.append(request.path)
        body = "<html><body><p>" + "document text " * 25 + "</p></body></html>"
        return web.Response(text=body, content_type="text/html")

    app = web.Application()
    app.router.add_get("/start", redirect)
    app.router.add_get("/document", document)
    runner = web.AppRunner(app)
    await runner.setup()
    try:
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        origin = f"http://127.0.0.1:{runner.addresses[0][1]}"
        config = CrawlerRunConfig(cache_mode=CacheMode.ENABLED, max_retries=1)

        async with AsyncWebCrawler(
            crawler_strategy=AsyncHTTPCrawlerStrategy(), verbose=False
        ) as crawler:
            fresh = await crawler.arun(f"{origin}/start", config=config)
            cached = await crawler.arun(f"{origin}/start", config=config)

        assert fresh.success and fresh.cache_status == "miss"
        assert fresh.status_code == 200
        assert fresh.redirected_url == f"{origin}/document"
        assert cached.success and cached.cache_status == "hit"
        assert requests == ["/start", "/document"]
        assert (cached.status_code, cached.redirected_url) == (
            fresh.status_code,
            fresh.redirected_url,
        )
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_existing_cache_rows_can_be_refreshed_with_http_status(
    cache, monkeypatch
):
    url = "https://example.invalid/document"
    result = CrawlResult(
        url=url,
        html="<p>document text</p>",
        success=True,
        markdown=MarkdownGenerationResult(
            raw_markdown="document text",
            markdown_with_citations="",
            references_markdown="",
        ),
    )
    await cache.acache_url(result)

    # Reopen the file in the schema used before HTTP metadata was cached.
    async with aiosqlite.connect(cache.db_path) as db:
        async with db.execute("PRAGMA table_info(crawled_data)") as cursor:
            names = {column[1] for column in await cursor.fetchall()}
        for name in ("status_code", "redirected_status_code", "redirected_url"):
            if name in names:
                await db.execute(f"ALTER TABLE crawled_data DROP COLUMN {name}")
        await db.commit()

    reopened = async_database.AsyncDatabaseManager(max_retries=1)
    monkeypatch.setattr(reopened.version_manager, "needs_update", lambda: False)
    try:
        legacy = await reopened.aget_cached_url(url)
        assert legacy is not None
        assert str(legacy.markdown) == "document text"
        assert legacy.status_code is None
        assert legacy.redirected_status_code is None
        assert legacy.redirected_url is None

        result.status_code = 302
        result.redirected_status_code = 200
        result.redirected_url = "https://example.invalid/final"
        await reopened.acache_url(result)

        refreshed = await reopened.aget_cached_url(url)
        assert refreshed is not None
        assert (
            refreshed.status_code,
            refreshed.redirected_status_code,
            refreshed.redirected_url,
        ) == (302, 200, "https://example.invalid/final")
    finally:
        await reopened.cleanup()
