"""The settings of one crawl do not reach other crawls of the same browser.

Crawls share a browser context, so every setting that is fixed when the context
is created has to be part of its key. Real Chromium, local HTTP server only.
"""

import asyncio
import html
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
from crawl4ai.user_agent_generator import UAGen

# Reports what the server and the page can see of the crawl's settings.
# The filler text is there so the crawler's anti-bot check does not flag it.
_PAGE = """<html><body><p id="seen"></p><div id="host"></div>%s<script>
const host = document.getElementById('host');
host.attachShadow({mode: 'closed'});
document.getElementById('seen').textContent = JSON.stringify({
  http: %s, hint: %s, js: navigator.userAgent, shadow_open: host.shadowRoot !== null});
</script></body></html>"""
_FILL = "<p>" + "This page exists to test browser context settings. " * 20 + "</p>"


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        headers = [self.headers.get(name, "") for name in ("User-Agent", "sec-ch-ua")]
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write((_PAGE % (_FILL, *map(json.dumps, headers))).encode())

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def site():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()


async def _seen(crawler, url, **settings):
    result = await crawler.arun(
        url, config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS, **settings)
    )
    assert result.success, result.error_message
    text = re.search(r'<p id="seen">(.*?)</p>', result.html).group(1)
    return json.loads(html.unescape(text))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "settings",
    [
        {"flatten_shadow_dom": True},
        {"user_agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130.0.0.0"},
        {"user_agent_mode": "random"},
        {"magic": True},
    ],
    ids=lambda settings: next(iter(settings)),
)
async def test_settings_stay_with_their_crawl(site, settings):
    if settings.keys() & {"user_agent_mode", "magic"}:
        # Differs from the default for sure
        settings["user_agent_generator_config"] = {"browsers": ["Edge"]}
    async with AsyncWebCrawler(config=BrowserConfig(headless=True)) as crawler:
        default = await _seen(crawler, site)
        own = await _seen(crawler, site, **settings)
        assert own != default
        assert own["http"] == own["js"] == settings.get("user_agent", own["js"])
        assert own["hint"] == UAGen.generate_client_hints(own["http"])
        assert await _seen(crawler, site) == default
        # Equal crawls still share a context
        assert await _seen(crawler, site, **settings) == own
        assert len(crawler.crawler_strategy.browser_manager.contexts_by_config) == 2


@pytest.mark.asyncio
async def test_concurrent_crawls_keep_their_user_agent(site):
    agents = [f"Bot/{number}" for number in range(4)]
    async with AsyncWebCrawler(config=BrowserConfig(headless=True)) as crawler:
        seen = await asyncio.gather(
            *(_seen(crawler, site, user_agent=agent) for agent in agents)
        )
    assert [(s["http"], s["js"]) for s in seen] == [(a, a) for a in agents]
