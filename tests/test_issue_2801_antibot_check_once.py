"""Issue https://github.com/unclecode/crawl4ai/issues/2801: arun() runs the anti-bot check
is_blocked() two or three times on the same response.

Bug: the retry loop, the fallback decision and the final block check each call
is_blocked() on the same status code and html, so one crawl pays for the same
verdict 2-3 times (about 1-4 ms per call on real pages).
Expected: a check whose status and html equal the previous check's reuses its
verdict; every result (success, error message, crawl_stats) stays exactly what
develop gives.
"""

import pytest
import pytest_asyncio
from aiohttp import web

import crawl4ai.async_webcrawler as aw
from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
from crawl4ai.antibot_detector import is_blocked
from crawl4ai.async_configs import ProxyConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.models import AsyncCrawlResponse

FILLER = "<p>" + "Plain article text that a reader came for. " * 12 + "</p>"
NORMAL_HTML = (
    "<html><head><title>Normal</title></head><body><h1>Hello</h1>"
    + FILLER * 3
    + "</body></html>"
)
# Akamai reference marker: tier 1, blocked on any size and status
BLOCK_HTML = (
    "<html><head><title>Denied</title></head><body><h1>Access</h1>"
    "<p>Reference #18.2d351ab8.1557333295.a4e16ab</p>" + FILLER + "</body></html>"
)
# A real page that also carries a tier-1 marker (the ccd24aa8 Walmart case)
FALLBACK_HTML_WITH_MARKER = (
    "<html><head><script>window._pxAppId = 'PX123';</script></head><body>"
    "<h1>Product</h1>" + FILLER * 3 + "</body></html>"
)
# A large single-page-app shell served with 403 (the 254ef051 Reddit case)
SPA_403_HTML = (
    "<html><head><style>" + ".c{color:red}" * 9000 + "</style></head><body>"
    "<div id='root'></div><script>" + "var a=1;" * 3000 + "</script>"
    "<p>You've been blocked by network security.</p></body></html>"
)

BLOCK_PREFIX = "Blocked by anti-bot protection: "


@pytest_asyncio.fixture
async def server():
    def page(body):
        async def handler(request):
            return web.Response(text=body, content_type="text/html")

        return handler

    app = web.Application()
    app.router.add_get("/ok", page(NORMAL_HTML))
    app.router.add_get("/blocked", page(BLOCK_HTML))
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    await runner.cleanup()


@pytest.fixture
def calls(monkeypatch):
    """Count the calls arun() makes to is_blocked (the real function runs)."""
    seen = []

    def counting(status_code, html, *args, **kwargs):
        seen.append(status_code)
        return is_blocked(status_code, html, *args, **kwargs)

    monkeypatch.setattr(aw, "is_blocked", counting)
    return seen


class ScriptedStrategy(AsyncHTTPCrawlerStrategy):
    """Answers each crawl() from a script: a response, or an exception to raise.
    Used for paths a plain local server cannot produce (a proxy that fails,
    a download, a placeholder)."""

    def __init__(self, steps):
        super().__init__()
        self.steps = list(steps)

    async def crawl(self, url, config=None, **kwargs):
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def _response(html, status=200, **kw):
    return AsyncCrawlResponse(html=html, status_code=status, response_headers={}, **kw)


async def _run(url, strategy=None, **cfg):
    config = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, verbose=False, **cfg)
    async with AsyncWebCrawler(
        crawler_strategy=strategy or AsyncHTTPCrawlerStrategy(),
        config=BrowserConfig(verbose=False),
    ) as crawler:
        return await crawler.arun(url, config=config)


async def _fallback_with_marker(url):
    return FALLBACK_HTML_WITH_MARKER


async def _fallback_empty(url):
    return ""


# --- the bug: the same verdict computed again (fail on develop) ---


@pytest.mark.asyncio
async def test_normal_page_is_checked_once(server, calls):
    await _run(f"{server}/ok")
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_blocked_page_is_checked_once(server, calls):
    await _run(f"{server}/blocked")
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_blocked_page_with_failed_fallback_is_checked_once(server, calls):
    await _run(f"{server}/blocked", fallback_fetch_function=_fallback_empty)
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_large_403_page_is_checked_once(calls):
    # a 403 page as a browser returns it (the HTTP strategy raises on 403)
    await _run(
        "http://127.0.0.1:1/spa", ScriptedStrategy([_response(SPA_403_HTML, 403)])
    )
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_retries_on_the_same_block_page_are_checked_once(server, calls):
    # 2 attempts get the same status and html: the verdict cannot differ
    await _run(f"{server}/blocked", max_retries=1)
    assert len(calls) == 1


# --- results stay as on develop (pass on both sides) ---


@pytest.mark.asyncio
async def test_normal_page_succeeds(server):
    result = await _run(f"{server}/ok")
    assert result.success is True


@pytest.mark.asyncio
async def test_blocked_page_fails_with_its_reason(server):
    result = await _run(f"{server}/blocked")
    assert result.error_message == BLOCK_PREFIX + is_blocked(200, BLOCK_HTML)[1]


@pytest.mark.asyncio
async def test_large_403_page_fails_with_its_reason():
    result = await _run(
        "http://127.0.0.1:1/spa", ScriptedStrategy([_response(SPA_403_HTML, 403)])
    )
    assert result.error_message == BLOCK_PREFIX + is_blocked(403, SPA_403_HTML)[1]


@pytest.mark.asyncio
async def test_retries_are_still_made(server):
    result = await _run(f"{server}/blocked", max_retries=1)
    assert result.crawl_stats["attempts"] == 2


@pytest.mark.asyncio
async def test_fallback_success_is_not_rechecked(server):
    # ccd24aa8: a successful fallback is final, even with a marker in its html
    result = await _run(
        f"{server}/blocked", fallback_fetch_function=_fallback_with_marker
    )
    assert (result.success, result.crawl_stats["resolved_by"]) == (
        True,
        "fallback_fetch",
    )


@pytest.mark.asyncio
async def test_failed_fallback_keeps_the_block_reason(server):
    # 3ecd8520: a failed fallback must still mark the blocked page as failed
    result = await _run(f"{server}/blocked", fallback_fetch_function=_fallback_empty)
    assert result.error_message == BLOCK_PREFIX + is_blocked(200, BLOCK_HTML)[1]


@pytest.mark.asyncio
async def test_fallback_is_called_for_a_blocked_page(server):
    seen = []

    async def fallback(url):
        seen.append(url)
        return ""

    await _run(f"{server}/blocked", fallback_fetch_function=fallback)
    assert len(seen) == 1


@pytest.mark.asyncio
async def test_block_reason_survives_a_later_proxy_error():
    # proxy 1 gets a block page, proxy 2 raises: the result is proxy 1's page,
    # and its message names the block, not the proxy error
    strategy = ScriptedStrategy([_response(BLOCK_HTML), RuntimeError("proxy 2 down")])
    proxies = [
        ProxyConfig(server="http://127.0.0.1:9"),
        ProxyConfig(server="http://127.0.0.1:10"),
    ]
    result = await _run("http://127.0.0.1:1/x", strategy, proxy_config=proxies)
    assert result.error_message == BLOCK_PREFIX + is_blocked(200, BLOCK_HTML)[1]


@pytest.mark.asyncio
async def test_block_reason_survives_a_later_proxy_error_with_failed_fallback():
    strategy = ScriptedStrategy([_response(BLOCK_HTML), RuntimeError("proxy 2 down")])
    proxies = [
        ProxyConfig(server="http://127.0.0.1:9"),
        ProxyConfig(server="http://127.0.0.1:10"),
    ]
    result = await _run(
        "http://127.0.0.1:1/x",
        strategy,
        proxy_config=proxies,
        fallback_fetch_function=_fallback_empty,
    )
    assert result.error_message == BLOCK_PREFIX + is_blocked(200, BLOCK_HTML)[1]


@pytest.mark.asyncio
async def test_second_proxy_page_is_judged_on_its_own_html():
    # proxy 1 blocked, proxy 2 returns a normal page: success on proxy 2
    strategy = ScriptedStrategy([_response(BLOCK_HTML), _response(NORMAL_HTML)])
    proxies = [
        ProxyConfig(server="http://127.0.0.1:9"),
        ProxyConfig(server="http://127.0.0.1:10"),
    ]
    result = await _run("http://127.0.0.1:1/x", strategy, proxy_config=proxies)
    assert (result.success, result.crawl_stats["resolved_by"]) == (True, "proxy")


def _same_html_403_then_200():
    strategy = ScriptedStrategy(
        [_response(NORMAL_HTML, 403), _response(NORMAL_HTML, 200)]
    )
    proxies = [
        ProxyConfig(server="http://127.0.0.1:9"),
        ProxyConfig(server="http://127.0.0.1:10"),
    ]
    return strategy, proxies


@pytest.mark.asyncio
async def test_same_html_with_another_status_is_judged_again():
    # same html, 403 then 200: the 403 is a block, the 200 is not
    strategy, proxies = _same_html_403_then_200()
    result = await _run("http://127.0.0.1:1/x", strategy, proxy_config=proxies)
    assert (result.success, result.crawl_stats["resolved_by"]) == (True, "proxy")


@pytest.mark.asyncio
async def test_same_html_with_another_status_is_checked_twice(calls):
    # 403 and 200 are both checked; the final check reuses the 200 verdict
    strategy, proxies = _same_html_403_then_200()
    await _run("http://127.0.0.1:1/x", strategy, proxy_config=proxies)
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_download_is_not_marked_blocked():
    # 70591706: html is empty by design for a download; the final check skips it
    strategy = ScriptedStrategy([_response("", downloaded_files=["/tmp/file.pdf"])])
    result = await _run("http://127.0.0.1:1/file.pdf", strategy)
    assert result.success is True


@pytest.mark.asyncio
@pytest.mark.parametrize("html", ["", "<html><head></head><body></body></html>"])
async def test_binary_download_skips_retries_and_fallback(tmp_path, html):
    file = tmp_path / "file.zip"
    file.write_bytes(b"PK")
    response = _response(html, downloaded_files=[str(file)])
    result = await _run(
        "http://127.0.0.1:1/file.zip",
        ScriptedStrategy([response, response]),
        max_retries=1,
        fallback_fetch_function=_fallback_with_marker,
    )
    assert result.crawl_stats["attempts"] == 1
    assert result.crawl_stats["fallback_fetch_used"] is False
    assert result.downloaded_files == [str(file)]


@pytest.mark.asyncio
async def test_empty_download_is_retried(tmp_path):
    file = tmp_path / "file.json"
    file.touch()
    result = await _run(
        "http://127.0.0.1:1/file.json",
        ScriptedStrategy(
            [_response("", downloaded_files=[str(file)]), _response(NORMAL_HTML)]
        ),
        max_retries=1,
    )
    assert result.crawl_stats["attempts"] == 2
    assert not result.downloaded_files


@pytest.mark.asyncio
async def test_placeholder_html_is_never_checked(calls):
    strategy = ScriptedStrategy([_response("<html>stub</html>", placeholder_html=True)])
    await _run("http://127.0.0.1:1/doc.pdf", strategy)
    assert len(calls) == 0


@pytest.mark.asyncio
async def test_raw_html_is_never_checked(calls):
    await _run("raw:" + BLOCK_HTML)
    assert len(calls) == 0


class AlteringCrawler(AsyncWebCrawler):
    """A subclass whose aprocess_html changes the html it was given."""

    async def aprocess_html(self, *args, **kwargs):
        result = await super().aprocess_html(*args, **kwargs)
        result.html = BLOCK_HTML
        return result


@pytest.mark.asyncio
async def test_html_changed_by_a_subclass_is_judged_again(calls):
    # the loop judges the fetched (normal) html; the final check must judge the
    # html the result holds now (a block page), as on develop
    strategy = ScriptedStrategy([_response(NORMAL_HTML)])
    config = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, verbose=False)
    async with AlteringCrawler(
        crawler_strategy=strategy, config=BrowserConfig(verbose=False)
    ) as crawler:
        result = await crawler.arun("http://127.0.0.1:1/x", config=config)
    assert result.error_message == BLOCK_PREFIX + is_blocked(200, BLOCK_HTML)[1]
