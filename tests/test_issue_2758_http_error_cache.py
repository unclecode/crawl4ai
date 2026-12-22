"""
Issue: https://github.com/unclecode/crawl4ai/issues/2758
Bug: with CacheMode.ENABLED, an HTML page served with a 5xx status is written to the cache and
replayed as success=True, so the site is not asked again after it recovers.
Expected: a 5xx page is not cached, also when it is reached through a redirect (then the 5xx is in
redirected_status_code, and status_code holds the first response, e.g. 302). The next crawl fetches again.
4xx (404/410) is a design choice (the issue offers 5xx-only, PR #2759 keeps 4xx cached, RFC 9111 allows
it): those tests assert the CURRENT behaviour (cached), so a fix does not change it by mistake.
"""

import pytest
import pytest_asyncio
from aiohttp import web

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.async_database import async_db_manager
from crawl4ai.utils import ensure_content_dirs

REAL = (
    "<html><head><title>Real</title></head><body><h1>Real page</h1><p>"
    + "This is the real page content after the site came back. " * 8
    + "</p></body></html>"
)
FAILED = (
    "<html><head><title>Oops</title></head><body><h1>Oops</h1><p>"
    + "Our server had a problem with this request. Please come back in a while. " * 6
    + "</p></body></html>"
)


@pytest_asyncio.fixture(autouse=True)
async def temp_cache(tmp_path, monkeypatch):
    """A fresh cache per test: a row from an earlier test (same random port) must not
    turn the first crawl into a cache hit, and the user's ~/.crawl4ai stays untouched.
    """
    monkeypatch.setattr(async_db_manager, "db_path", str(tmp_path / "crawl4ai.db"))
    monkeypatch.setattr(
        async_db_manager, "content_paths", ensure_content_dirs(str(tmp_path))
    )
    # initialize() would otherwise mark the real cache as migrated
    monkeypatch.setattr(async_db_manager.version_manager, "needs_update", lambda: False)
    # initialize() on the temp DB must not leave the real manager marked as ready
    monkeypatch.setattr(async_db_manager, "_initialized", False)
    await async_db_manager.ainit_db()
    await async_db_manager.update_db_schema()
    yield
    await async_db_manager.cleanup()


async def _serve(first_status):
    """/page answers first_status once, then 200.
    /start 302s to /page; /hop 301s to /start (a two-hop chain)."""
    hits = {"page": 0}

    async def page(request):
        hits["page"] += 1
        status = first_status if hits["page"] == 1 else 200
        body = FAILED if hits["page"] == 1 else REAL
        return web.Response(status=status, text=body, content_type="text/html")

    async def start(request):
        raise web.HTTPFound("/page")

    async def hop(request):
        raise web.HTTPMovedPermanently("/start")

    app = web.Application()
    app.router.add_get("/page", page)
    app.router.add_get("/start", start)
    app.router.add_get("/hop", hop)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, hits, f"http://127.0.0.1:{port}"


async def _crawl(url, times=2, strategy=None):
    cfg = CrawlerRunConfig(cache_mode=CacheMode.ENABLED, verbose=False)
    kwargs = (
        {"crawler_strategy": strategy}
        if strategy
        else {"config": BrowserConfig(headless=True, verbose=False)}
    )
    async with AsyncWebCrawler(**kwargs) as crawler:
        return [await crawler.arun(url, config=cfg) for _ in range(times)]


@pytest.mark.asyncio
async def test_normal_page_is_cached():
    """Control: a 200 page is cached, the second crawl is a cache hit."""
    runner, hits, base = await _serve(200)
    try:
        first, second = await _crawl(f"{base}/page")
        assert first.success and first.status_code == 200
        assert second.cache_status == "hit"
        assert hits["page"] == 1
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [500, 502, 504, 599])
async def test_5xx_page_is_not_cached(status):
    runner, hits, base = await _serve(status)
    try:
        first, second = await _crawl(f"{base}/page")
        assert first.success and first.status_code == status
        assert (
            hits["page"] == 2
        ), f"{status} page was cached: the server saw {hits['page']} request(s)"
        assert "Real page" in (second.html or "")
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [500, 502, 504])
async def test_redirect_to_5xx_page_is_not_cached(status):
    """status_code is the FIRST response (302); the 5xx is in redirected_status_code.
    After the site recovers, the good page is cached as usual (third crawl is a hit)."""
    runner, hits, base = await _serve(status)
    try:
        first, second, third = await _crawl(f"{base}/start", times=3)
        assert first.success  # not "blocked": the cache check itself must skip it
        assert (first.status_code, first.redirected_status_code) == (302, status)
        assert (
            hits["page"] == 2
        ), f"redirected {status} page was cached: the server saw {hits['page']} request(s)"
        assert "Real page" in (second.html or "")
        assert third.cache_status == "hit" and "Real page" in (third.html or "")
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_two_hop_redirect_to_5xx_page_is_not_cached():
    """301 -> 302 -> 500: the final status decides, however long the chain."""
    runner, hits, base = await _serve(500)
    try:
        first, second = await _crawl(f"{base}/hop")
        assert first.success  # not "blocked": the cache check itself must skip it
        assert (first.status_code, first.redirected_status_code) == (301, 500)
        assert (
            hits["page"] == 2
        ), f"two-hop 500 page was cached: the server saw {hits['page']} request(s)"
        assert "Real page" in (second.html or "")
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_redirect_to_good_page_is_cached():
    """301 -> 302 -> 200 must still be cached (status_code is 301, the final status is 200)."""
    runner, hits, base = await _serve(200)
    try:
        first, second = await _crawl(f"{base}/hop")
        assert (first.status_code, first.redirected_status_code) == (301, 200)
        assert second.cache_status == "hit"
        assert hits["page"] == 1
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [404, 410])
async def test_4xx_page_is_still_cached_design_choice(status):
    """Design choice (not a bug): 404/410 are cacheable (RFC 9111); the issue offers 5xx-only and
    PR #2759 keeps 4xx cached. Asserts the CURRENT behaviour."""
    runner, hits, base = await _serve(status)
    try:
        first, second = await _crawl(f"{base}/page")
        assert first.status_code == status
        assert second.cache_status == "hit"
        assert hits["page"] == 1
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_redirect_to_404_is_still_cached_design_choice():
    """Design choice, through a redirect too: 302 -> 404 stays cached (same rule as a direct 404)."""
    runner, hits, base = await _serve(404)
    try:
        first, second = await _crawl(f"{base}/start")
        assert (first.status_code, first.redirected_status_code) == (302, 404)
        assert second.cache_status == "hit"
        assert hits["page"] == 1
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_http_strategy_redirect_to_5xx_is_not_cached():
    """AsyncHTTPCrawlerStrategy: aiohttp follows the redirect and any final non-2xx status raises
    HTTPStatusError, so the crawl fails (success=False, status_code=None) and nothing is cached.
    """
    runner, hits, base = await _serve(500)
    try:
        first, second = await _crawl(
            f"{base}/start", strategy=AsyncHTTPCrawlerStrategy()
        )
        assert not first.success
        assert (
            hits["page"] == 2
        ), f"HTTP strategy cached a 500 page: the server saw {hits['page']} request(s)"
        assert second.success and "Real page" in (second.html or "")
    finally:
        await runner.cleanup()


@pytest.mark.asyncio
async def test_http_strategy_good_page_is_cached():
    """Control for the HTTP strategy: a 302 -> 200 page is cached."""
    runner, hits, base = await _serve(200)
    try:
        first, second = await _crawl(
            f"{base}/start", strategy=AsyncHTTPCrawlerStrategy()
        )
        assert first.success
        assert second.cache_status == "hit"
        assert hits["page"] == 1
    finally:
        await runner.cleanup()
