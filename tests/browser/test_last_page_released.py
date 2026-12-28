"""A crawl without a session must not leave its page on the crawled site.

When the crawl's page was the only page in a headless or managed browser, the
cleanup kept it open (so the browser stays up) but left it on the crawled URL,
where the site's scripts kept running for the life of the crawler (#2657).
"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

BODY = (
    "<html><head><title>Busy</title></head><body>"
    + "".join(f"<p>Paragraph {i} with enough words to read as a real page.</p>" for i in range(100))
    # Busy loop that starts after the crawl has returned.
    + "<script>setTimeout(() => { while (true) {} }, 3000);</script>"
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
@pytest.mark.parametrize("managed", [False, True], ids=["playwright", "managed"])
async def test_last_page_leaves_crawled_site(url, managed):
    cfg = BrowserConfig(headless=True, use_managed_browser=managed, verbose=False)
    async with AsyncWebCrawler(config=cfg) as c:
        run = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, verbose=False)
        for _ in range(2):
            r = await c.arun(url, config=run)
            assert r.success, r.error_message

        browser = c.crawler_strategy.browser_manager.browser
        open_urls = [p.url for ctx in browser.contexts for p in ctx.pages]
        assert all(u == "about:blank" for u in open_urls), open_urls


@pytest.mark.asyncio
async def test_empty_page_left_behind_gets_stealth(url):
    # In managed mode get_page() reuses the empty page without applying
    # stealth, so the cleanup that opens it must apply it.
    cfg = BrowserConfig(headless=True, use_managed_browser=True, enable_stealth=True, verbose=False)
    async with AsyncWebCrawler(config=cfg) as c:
        bm = c.crawler_strategy.browser_manager
        stealthed = set()
        apply = bm._apply_stealth_to_page

        async def spy(page):
            stealthed.add(page)
            await apply(page)

        bm._apply_stealth_to_page = spy

        r = await c.arun(url, config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS, verbose=False))
        assert r.success, r.error_message

        left = [p for ctx in bm.browser.contexts for p in ctx.pages]
        assert left and all(p in stealthed for p in left), left
