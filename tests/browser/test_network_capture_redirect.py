"""capture_network_requests records a redirect like any other response.

A redirect has no body, so reading it fails. The handler then used a variable
that was never set, and the redirect was recorded as a "response_capture_error"
without its status and headers.
Loopback only; needs a local Chromium.
"""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig

PAGE = b"""<html><body><h1>Home</h1><p>Enough visible text that the page
is not taken for an empty shell by the anti-bot check.</p></body></html>"""


@pytest.fixture
def base_url():
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/old":
                self.send_response(302)
                self.send_header("Location", "/home")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(PAGE)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


@pytest.mark.asyncio
async def test_redirect_is_captured_as_a_response(base_url):
    async with AsyncWebCrawler(
        config=BrowserConfig(headless=True, verbose=False)
    ) as crawler:
        result = await crawler.arun(
            url=f"{base_url}/old",
            config=CrawlerRunConfig(capture_network_requests=True, cache_mode="bypass"),
        )
    assert result.success, result.error_message

    events = result.network_requests
    assert "response_capture_error" not in [e["event_type"] for e in events]
    responses = {e["url"]: e for e in events if e["event_type"] == "response"}

    redirect = responses[f"{base_url}/old"]
    assert redirect["status"] == 302
    assert redirect["headers"]["location"] == "/home"
    assert redirect["body"] == {"text": None}
    # A response with a body still has its text
    assert "Enough visible text" in responses[f"{base_url}/home"]["body"]["text"]
