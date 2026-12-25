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

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig, UndetectedAdapter
from crawl4ai.async_crawler_strategy import AsyncPlaywrightCrawlerStrategy

PDF = b"%PDF-1.4\n" + b"0" * 400_000


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/embed.html" or self.path == "/moved.pdf":
            body = b"<html><body><p>" + b"Page text stays here. " * 40 + b"</p><iframe src='/in.pdf'></iframe></body></html>"
            self.send_response(302 if self.path == "/moved.pdf" else 200)
            self.send_header("Location", "/target.pdf")
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        if self.path == "/named.pdf":
            self.send_header("Content-Disposition", 'inline; filename="report.pdf"')
        self.send_header("Content-Type", "application/pdf")
        self.send_header("Content-Length", str(len(PDF)))
        self.end_headers()
        # Slow enough that the crawl returns before the download finishes;
        # /stuck.pdf is slower than the test's page_timeout
        delay = 0.5 if self.path.startswith("/stuck") else 0.2
        for i in range(0, len(PDF), 40_000):
            self.wfile.write(PDF[i : i + 40_000])
            self.wfile.flush()
            time.sleep(delay)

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


@pytest.mark.asyncio
async def test_download_past_page_timeout_stops_with_the_crawl(base, tmp_path):
    # A session keeps its page open after the crawl, so a download still
    # running at the page_timeout cap would finish later and add to a result
    # the caller already has.
    cfg = BrowserConfig(headless=True, accept_downloads=True, downloads_path=str(tmp_path), verbose=False)
    run = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, session_id="s", page_timeout=2000, verbose=False)
    async with AsyncWebCrawler(config=cfg) as c:
        r = await c.arun(f"{base}/stuck.pdf", config=run)
        files = r.downloaded_files
        await asyncio.sleep(6)  # well past when the download would finish
        assert r.downloaded_files is files and not files
        # (the browser keeps its own temp copy there under a random name)
        assert "stuck.pdf" not in os.listdir(tmp_path)


@pytest.mark.asyncio
@pytest.mark.parametrize("path, name", [("named.pdf", "report.pdf"), ("moved.pdf", "target.pdf")])
async def test_pdf_filename_and_redirect(base, tmp_path, path, name):
    cfg = BrowserConfig(headless=True, accept_downloads=True, downloads_path=str(tmp_path), verbose=False)
    async with AsyncWebCrawler(config=cfg) as c:
        r = await c.arun(f"{base}/{path}", config=RUN)
    assert r.downloaded_files == [str(tmp_path / name)]


@pytest.mark.asyncio
async def test_embedded_pdf_is_not_downloaded(base, tmp_path):
    cfg = BrowserConfig(headless=True, accept_downloads=True, downloads_path=str(tmp_path), verbose=False)
    async with AsyncWebCrawler(config=cfg) as c:
        r = await c.arun(f"{base}/embed.html", config=RUN)
    assert r.success and "Page text stays here." in r.html
    assert not r.downloaded_files


@pytest.mark.asyncio
async def test_session_crawls_keep_their_own_files(base, tmp_path):
    cfg = BrowserConfig(headless=True, accept_downloads=True, downloads_path=str(tmp_path), verbose=False)
    run = CrawlerRunConfig(cache_mode=CacheMode.BYPASS, session_id="s", verbose=False)
    async with AsyncWebCrawler(config=cfg) as c:
        r1 = await c.arun(f"{base}/e.pdf", config=run)
        r2 = await c.arun(f"{base}/f.pdf", config=run)
    assert [os.path.basename(f) for f in r1.downloaded_files] == ["e.pdf"]
    assert [os.path.basename(f) for f in r2.downloaded_files] == ["f.pdf"]


@pytest.mark.asyncio
async def test_undetected_browser_downloads(base, tmp_path):
    cfg = BrowserConfig(headless=True, accept_downloads=True, downloads_path=str(tmp_path), verbose=False)
    strategy = AsyncPlaywrightCrawlerStrategy(browser_config=cfg, browser_adapter=UndetectedAdapter())
    async with AsyncWebCrawler(config=cfg, crawler_strategy=strategy) as c:
        r = await c.arun(f"{base}/g.pdf", config=RUN)
    assert r.success, r.error_message
    assert r.downloaded_files == [str(tmp_path / "g.pdf")]
