"""
CrawlerRunConfig.user_agent must work with every crawler strategy and must be the
agent that check_robots_txt matches against.
"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
from crawl4ai.async_configs import HTTPCrawlerConfig
from crawl4ai.async_crawler_strategy import (
    AsyncCrawlerStrategy,
    AsyncHTTPCrawlerStrategy,
)
from crawl4ai.models import AsyncCrawlResponse
from crawl4ai.utils import RobotsParser

PAGE = (
    "<html><head><title>Page</title></head><body><main><h1>Page</h1><p>"
    + "Plenty of ordinary words for the page body. " * 20
    + "</p></main></body></html>"
)
ROBOTS = "User-agent: MyBot\nDisallow: /private\n\nUser-agent: *\nDisallow: /others\n"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        robots = self.path == "/robots.txt"
        if not robots:
            self.server.agents.append(self.headers.get_all("User-Agent"))
        body = (ROBOTS if robots else PAGE).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain" if robots else "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.agents = []
    httpd.base = f"http://127.0.0.1:{httpd.server_port}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def run_config(**kwargs):
    return CrawlerRunConfig(cache_mode=CacheMode.BYPASS, verbose=False, **kwargs)


def http_crawler(headers=None, **kwargs):
    strategy = AsyncHTTPCrawlerStrategy(HTTPCrawlerConfig(headers=headers))
    return AsyncWebCrawler(crawler_strategy=strategy, verbose=False, **kwargs)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "headers", [None, {"User-Agent": "FromHeaders/1"}, {"user-agent": "FromHeaders/1"}]
)
async def test_http_strategy_sends_the_run_config_user_agent(server, headers):
    async with http_crawler(headers) as crawler:
        result = await crawler.arun(
            server.base, config=run_config(user_agent="MyBot/1.0")
        )
        assert result.success, result.error_message
        # Only for that crawl: the next one is back to the strategy's own agent
        await crawler.arun(server.base, config=run_config())

    assert server.agents[0] == ["MyBot/1.0"]
    assert len(server.agents[1]) == 1
    assert "MyBot" not in server.agents[1][0]
    if headers:
        assert server.agents[1] == ["FromHeaders/1"]


@pytest.mark.asyncio
async def test_strategy_without_its_own_update_user_agent():
    class CannedStrategy(AsyncCrawlerStrategy):
        async def crawl(self, url, config=None, **kwargs):
            return AsyncCrawlResponse(html=PAGE, response_headers={}, status_code=200)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

    async with AsyncWebCrawler(
        crawler_strategy=CannedStrategy(), verbose=False
    ) as crawler:
        result = await crawler.arun(
            "https://example.com", config=run_config(user_agent="MyBot/1.0")
        )
    assert result.success, result.error_message


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "browser_agent, run_agent, path, allowed",
    [
        ("Other/1.0", "MyBot/1.0", "/private", False),
        ("Other/1.0", "MyBot/1.0", "/others", True),
        # Without a run-level agent the browser's own one is still used
        ("MyBot/1.0", None, "/private", False),
        ("Other/1.0", None, "/private", True),
    ],
)
async def test_robots_txt_is_checked_for_the_run_config_user_agent(
    server, tmp_path, browser_agent, run_agent, path, allowed
):
    async with http_crawler(config=BrowserConfig(user_agent=browser_agent)) as crawler:
        crawler.robots_parser = RobotsParser(cache_dir=str(tmp_path))
        result = await crawler.arun(
            server.base + path,
            config=run_config(check_robots_txt=True, user_agent=run_agent),
        )

    assert result.success is allowed, result.error_message
    assert len(server.agents) == (1 if allowed else 0)
    if not allowed:
        assert result.status_code == 403
        assert result.error_message == "Access denied by robots.txt"
