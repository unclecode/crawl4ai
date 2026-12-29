"""A successful fetch can capture a page before JavaScript renders it (#2786)."""

from unittest.mock import AsyncMock, Mock

import pytest

from crawl4ai import AsyncWebCrawler, CacheMode, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.models import AsyncCrawlResponse

URL = "https://example.org/route"
SHELL = (
    "<html><body><noscript><p>Enable JavaScript to see the route planner "
    "and live traffic updates for your journey.</p></noscript>"
    '<div id="root"></div><script src="/app.js"></script></body></html>'
)


async def crawl(html=SHELL, *, url=URL, status=200, prefetch=False, **kwargs):
    response = AsyncCrawlResponse(
        html=html, status_code=status, response_headers={}, **kwargs
    )
    strategy = AsyncHTTPCrawlerStrategy()
    strategy.crawl = AsyncMock(return_value=response)
    logger = Mock()
    config = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, prefetch=prefetch)
    async with AsyncWebCrawler(crawler_strategy=strategy, logger=logger) as crawler:
        result = await crawler.arun(url, config=config)
    return result, logger.warning


@pytest.mark.asyncio
@pytest.mark.parametrize("status, final_status", [(200, None), (202, None), (302, 200)])
async def test_empty_markdown_warns_once_without_failing(status, final_status):
    result, warning = await crawl(
        url=URL + "?q=route", status=status, redirected_status_code=final_status
    )

    assert result.success
    assert not result.markdown.raw_markdown.strip()
    warning.assert_called_once()
    message = warning.call_args.kwargs["message"]
    assert "empty markdown" in message.lower()
    assert "wait_for" in message
    params = warning.call_args.kwargs["params"]
    assert params["status"] == (final_status or status)
    assert params["url"] == URL


@pytest.mark.asyncio
async def test_blocked_page_keeps_its_failure_without_a_render_warning():
    result, warning = await crawl("<html><body></body></html>")

    assert not result.success
    assert "Blocked by anti-bot" in result.error_message
    warning.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "options",
    [
        {"html": SHELL.replace("</div>", "<p>Traffic news</p></div>")},
        {"url": "raw:" + SHELL},
        {"prefetch": True},
        {"html": "", "downloaded_files": ["guide.pdf"]},
        {"placeholder_html": True},
        {"status": 204},
        {"status": 205},
        {"status": 302, "redirected_status_code": 500},
    ],
)
async def test_no_render_warning_for_other_results(options):
    result, warning = await crawl(**options)

    assert result.success, result.error_message
    warning.assert_not_called()
