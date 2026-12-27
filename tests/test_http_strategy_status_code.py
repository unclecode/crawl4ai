"""AsyncHTTPCrawlerStrategy: a non-2xx response keeps its status code."""

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from crawl4ai import AsyncWebCrawler, CacheMode, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy, HTTPStatusError


async def _status(request):
    return web.Response(status=int(request.match_info["code"]))


def _server():
    app = web.Application()
    app.router.add_get("/{code}", _status)
    return TestServer(app)


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [404, 429, 503])
async def test_result_has_the_status_code(code):
    async with _server() as server:
        async with AsyncWebCrawler(
            crawler_strategy=AsyncHTTPCrawlerStrategy()
        ) as crawler:
            result = await crawler.arun(
                str(server.make_url(f"/{code}")),
                config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS),
            )
    assert not result.success
    assert result.status_code == code


@pytest.mark.asyncio
async def test_strategy_raises_the_status_error_once():
    errors = []
    async with _server() as server, AsyncHTTPCrawlerStrategy() as strategy:
        strategy.set_hook("on_error", errors.append)
        with pytest.raises(HTTPStatusError) as caught:
            await strategy.crawl(str(server.make_url("/404")))
    assert caught.value.status_code == 404
    assert errors == [caught.value]


@pytest.mark.asyncio
async def test_error_does_not_show_a_password_in_the_url():
    async with _server() as server, AsyncHTTPCrawlerStrategy() as strategy:
        url = str(server.make_url("/401")).replace("http://", "http://user:secret@")
        with pytest.raises(HTTPStatusError) as caught:
            await strategy.crawl(url)
    assert "secret" not in str(caught.value)
