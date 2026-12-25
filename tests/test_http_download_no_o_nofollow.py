"""
AsyncHTTPCrawlerStrategy saves non-HTML responses (CSV, JSON, PDF, ...) through
``_nofollow_opener``, which used ``os.O_NOFOLLOW``. Windows has no
``O_NOFOLLOW``, so every such download failed there with
"module 'os' has no attribute 'O_NOFOLLOW'".

The tests remove ``os.O_NOFOLLOW`` to run the Windows code path on any OS.
Offline: the server is on 127.0.0.1.
"""

import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from crawl4ai.async_configs import CrawlerRunConfig, HTTPCrawlerConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy, _nofollow_opener

CSV = b"a,b\n1,2\n"


@pytest.fixture
def no_o_nofollow(monkeypatch):
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)


@pytest.fixture
def csv_server():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/csv")
            self.send_header("Content-Length", str(len(CSV)))
            self.end_headers()
            self.wfile.write(CSV)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/data.csv"
    server.shutdown()
    server.server_close()


@pytest.mark.asyncio
async def test_http_download_is_saved_without_o_nofollow(
    no_o_nofollow, csv_server, tmp_path
):
    strategy = AsyncHTTPCrawlerStrategy(HTTPCrawlerConfig(downloads_path=str(tmp_path)))
    async with strategy:
        response = await strategy.crawl(csv_server, CrawlerRunConfig())

    assert response.downloaded_files == [
        os.path.join(os.path.realpath(tmp_path), "data.csv")
    ]
    assert (tmp_path / "data.csv").read_bytes() == CSV
    assert response.html == CSV.decode()


def test_symlink_target_still_refused_without_o_nofollow(no_o_nofollow, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("original")
    target = tmp_path / "report.csv"
    try:
        os.symlink(outside, target)
    except (OSError, NotImplementedError):
        pytest.skip("this OS or user cannot create symlinks")

    with pytest.raises(OSError), open(target, "wb", opener=_nofollow_opener) as f:
        f.write(b"pwned")
    assert outside.read_text() == "original"
