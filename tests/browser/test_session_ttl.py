"""Reusing a session after it has been idle past session_ttl must give a working page.

get_page() used to schedule the expired session's kill as a background task and
then hand out that same session's page, which the task closed mid-crawl
("Target page, context or browser has been closed").
"""

import asyncio
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

BODY = (
    "<html><head><title>TTL</title></head><body>"
    + "".join(f"<p>Paragraph {i} with enough words to read as a real page.</p>" for i in range(100))
    + "</body></html>"
).encode()


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(BODY)))
        self.end_headers()
        self.wfile.write(BODY)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def url():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


@pytest.mark.asyncio
async def test_expired_session_is_replaced_not_closed_mid_crawl(url):
    async with AsyncWebCrawler(config=BrowserConfig(headless=True, verbose=False)) as c:
        bm = c.crawler_strategy.browser_manager
        bm.session_ttl = 1
        run = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, session_id="s", verbose=False)

        r = await c.arun(url, config=run)
        assert r.success, r.error_message
        old_page = bm.sessions["s"][1]

        await asyncio.sleep(1.5)  # idle past the TTL

        r = await c.arun(url, config=run)
        assert r.success, r.error_message
        assert old_page.is_closed()
        new_page = bm.sessions["s"][1]
        assert new_page is not old_page and not new_page.is_closed()


@pytest.mark.asyncio
async def test_concurrent_kill_of_same_session_closes_it_once(url):
    async with AsyncWebCrawler(config=BrowserConfig(headless=True, verbose=False)) as c:
        bm = c.crawler_strategy.browser_manager
        run = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, session_id="s", verbose=False)

        r = await c.arun(url, config=run)
        assert r.success, r.error_message

        # Two get_page() calls after the TTL both see the session as expired.
        await asyncio.gather(bm.kill_session("s"), bm.kill_session("s"))
        assert "s" not in bm.sessions
