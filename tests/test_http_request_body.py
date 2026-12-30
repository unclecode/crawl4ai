"""The HTTP strategy sends ``data`` and ``json`` with every method, not only POST."""
import pytest
import pytest_asyncio
from aiohttp import web

from crawl4ai.async_configs import CrawlerRunConfig, HTTPCrawlerConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy


@pytest_asyncio.fixture
async def echo_url():
    async def echo(request):
        body = await request.text()
        return web.Response(
            text=f"{request.method}|{body}", content_type="text/html"
        )

    app = web.Application()
    app.router.add_route("*", "/", echo)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    yield f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/"
    await runner.cleanup()


async def fetch(url, **config):
    strategy = AsyncHTTPCrawlerStrategy(browser_config=HTTPCrawlerConfig(**config))
    async with strategy:
        return (await strategy.crawl(url, CrawlerRunConfig())).html


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["POST", "post", "PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize(
    "body, sent", [({"json": {"q": "a"}}, '{"q": "a"}'), ({"data": {"q": "a"}}, "q=a")]
)
async def test_body_is_sent(echo_url, method, body, sent):
    assert await fetch(echo_url, method=method, **body) == f"{method.upper()}|{sent}"


@pytest.mark.asyncio
async def test_empty_json_object_is_sent(echo_url):
    assert await fetch(echo_url, method="POST", json={}) == "POST|{}"


@pytest.mark.asyncio
async def test_no_body_by_default(echo_url):
    assert await fetch(echo_url) == "GET|"
