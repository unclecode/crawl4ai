"""A css_selector with a comma list keeps every match, in page order.

_crawl_web used to split the selector at each comma and query the parts one by
one, so "h2, p" returned all headings and then all paragraphs, and ":is(h2, p)"
was cut in two. The scraper then applied the selector again to the result, where
the matches have lost their ancestors, so ".post p" in a list was dropped.
Loopback only; needs a local Chromium.
"""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy

PAGE = b"""<html><body>
<nav>Menu</nav>
<h1 class="title">Upgrade guide</h1>
<div class="post">
  <h2>Install</h2><p>Run the installer.</p>
  <h2>Configure</h2><p>Set the port.</p>
</div>
<footer>Contact</footer>
</body></html>"""

POST = "## Install\nRun the installer.\n## Configure\nSet the port."


@pytest.fixture
def url():
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


async def _markdown(url, selector, **crawler_args):
    crawler_args = crawler_args or {
        "config": BrowserConfig(headless=True, verbose=False)
    }
    async with AsyncWebCrawler(**crawler_args) as crawler:
        result = await crawler.arun(
            url=url, config=CrawlerRunConfig(css_selector=selector, cache_mode="bypass")
        )
    assert result.success, result.error_message
    return result.markdown.raw_markdown.strip()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("selector", "expected"),
    [
        # Matches come back in page order, not grouped by selector
        ("h2, p", POST),
        # A part that needs an ancestor is kept next to one that does not
        (".title, .post h2, .post p", f"# Upgrade guide\n{POST}"),
        ("h2, .post > p", POST),
        # A comma inside the selector does not separate anything
        (".post :is(h2, p)", POST),
        # One invalid selector does not lose the others
        ("h1, h2:nope(", "# Upgrade guide"),
        # A single selector works as before
        (".post", POST),
    ],
)
async def test_selector_list_in_the_browser(url, selector, expected):
    assert await _markdown(url, selector) == expected


@pytest.mark.asyncio
async def test_browser_and_http_crawls_agree(url):
    selector = ".title, .post h2, .post p"
    over_http = await _markdown(
        url, selector, crawler_strategy=AsyncHTTPCrawlerStrategy()
    )
    assert await _markdown(url, selector) == over_http
