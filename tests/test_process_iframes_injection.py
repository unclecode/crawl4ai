"""process_iframes must not run iframe markup as code in the parent page.

Report 2026-12 (process-iframes-js-injection): each frame's body was pasted
into a JS template literal, so ${...} in a cross-origin frame ran in the parent
origin. The parsed nodes were also adopted into the live page, so inline
handlers and srcdoc frames (same-origin with the parent) could run there too.

Each payload marks the parent's <html> element; the marks would show up in
result.html. Needs a browser, no network.
"""
import asyncio
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

MARK = "document.documentElement.setAttribute('data-pwn{}', '1')"
CHILD = (
    "<html><body><p>hello from child</p>"
    "<span>${1 + 1}</span>"
    "<b>${" + MARK.format(1) + "}</b>"
    '<img src="/missing.png" onerror="' + MARK.format(2) + '">'
    '<iframe srcdoc="<script>parent.' + MARK.format(3) + '</script>"></iframe>'
    "</body></html>"
)


def _serve(body_for_port):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body_for_port().encode())

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def test_iframe_content_is_inlined_as_inert_markup():
    child = _serve(lambda: CHILD)
    # localhost vs 127.0.0.1: the frame is cross-origin to the parent.
    parent = _serve(lambda: (
        "<html><head><title>parent</title></head><body><h1>Parent page</h1>"
        "<p>" + "Plenty of parent text so the page is not flagged as empty. " * 10 + "</p>"
        f"<iframe src='http://localhost:{child.server_port}/'></iframe></body></html>"
    ))
    cfg = CrawlerRunConfig(process_iframes=True, cache_mode=CacheMode.BYPASS,
                           delay_before_return_html=1)

    async def run():
        async with AsyncWebCrawler(config=BrowserConfig(headless=True, verbose=False)) as c:
            return await c.arun(f"http://127.0.0.1:{parent.server_port}/", config=cfg)

    try:
        html = asyncio.run(run()).html
    finally:
        child.shutdown()
        parent.shutdown()

    assert "hello from child" in html, "iframe content must still be inlined"
    assert "${1 + 1}" in html, "template expression was evaluated"
    assert not re.search(r"data-pwn\d=", html), "iframe markup ran code in the parent page"
