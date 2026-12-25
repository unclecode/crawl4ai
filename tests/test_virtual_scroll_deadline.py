"""Virtual scroll stops at page_timeout.

Report 2026-12 (docker-virtual-scroll-unclamped): the scroll loop runs inside
one page.evaluate() and slept scroll_count * wait_after_scroll seconds with no
deadline, unlike scan_full_page. A config dict also skips the untrusted clamp,
so the loop itself has to be bounded. Needs a browser, no network.
"""
import asyncio
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

PAGE = (b"<html><body><h1>Feed</h1><p>" + b"Some text so the page is not empty. " * 20 +
        b"</p><div id=box style='height:100px;overflow:auto'>" + b"<p>row</p>" * 500 +
        b"</div></body></html>")


@pytest.fixture(scope="module")
def url():
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


def test_virtual_scroll_stops_at_page_timeout(url):
    # 5 scrolls x 3 s = 15 s asked; page_timeout allows 3 s. A plain dict, as
    # an untyped request body would send it.
    cfg = CrawlerRunConfig(
        page_timeout=3000,
        cache_mode=CacheMode.BYPASS,
        virtual_scroll_config={"container_selector": "#box", "scroll_count": 5,
                               "wait_after_scroll": 3, "scroll_by": 10},
    )

    async def run():
        async with AsyncWebCrawler(config=BrowserConfig(headless=True, verbose=False)) as c:
            started = time.monotonic()
            result = await c.arun(url, config=cfg)
            return result, time.monotonic() - started

    result, elapsed = asyncio.run(run())
    assert elapsed < 8, f"virtual scroll ran past page_timeout: {elapsed:.1f}s"
    assert "row" in result.html
