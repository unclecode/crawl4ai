"""Crawling a direct file URL must deliver the file in downloaded_files (#2628).

The download was saved by a task nobody awaited, so a slow download was
cancelled when the page was torn down. With accept_downloads=True and no
downloads_path, the save failed on a None path. The list of saved files was
also shared by all crawls, so concurrent crawls could see each other's files.
"""

import asyncio
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig

PDF = b"%PDF-1.4\n" + b"0" * 400_000


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(len(PDF)))
        self.end_headers()
        # Slow enough that the crawl returns before the download finishes
        for i in range(0, len(PDF), 40_000):
            self.wfile.write(PDF[i : i + 40_000])
            self.wfile.flush()
            time.sleep(0.2)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def base():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


RUN = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, verbose=False)


@pytest.mark.asyncio
async def test_slow_download_is_saved(base, tmp_path):
    cfg = BrowserConfig(headless=True, accept_downloads=True, downloads_path=str(tmp_path), verbose=False)
    async with AsyncWebCrawler(config=cfg) as c:
        r = await c.arun(f"{base}/a.pdf", config=RUN)
    assert r.success, r.error_message
    assert r.downloaded_files == [str(tmp_path / "a.pdf")]
    assert os.path.getsize(r.downloaded_files[0]) == len(PDF)


@pytest.mark.asyncio
async def test_download_without_downloads_path(base, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = BrowserConfig(headless=True, accept_downloads=True, verbose=False)
    async with AsyncWebCrawler(config=cfg) as c:
        r = await c.arun(f"{base}/b.pdf", config=RUN)
    assert r.success, r.error_message
    assert r.downloaded_files == [str(tmp_path / "downloads" / "b.pdf")]


@pytest.mark.asyncio
async def test_concurrent_crawls_keep_their_own_files(base, tmp_path):
    cfg = BrowserConfig(headless=True, accept_downloads=True, downloads_path=str(tmp_path), verbose=False)
    async with AsyncWebCrawler(config=cfg) as c:
        r1, r2 = await asyncio.gather(c.arun(f"{base}/c.pdf", config=RUN), c.arun(f"{base}/d.pdf", config=RUN))
    assert [os.path.basename(f) for f in r1.downloaded_files or []] == ["c.pdf"]
    assert [os.path.basename(f) for f in r2.downloaded_files or []] == ["d.pdf"]
