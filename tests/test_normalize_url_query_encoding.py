"""Percent-encoded query values that are not UTF-8 stay as the page wrote them.

Sites in GBK, Shift_JIS or Windows-1251 link to e.g. ?keyword=%CA%D6%BB%FA.
The normalizers decoded that as UTF-8, replaced the bytes that did not fit with
U+FFFD (%EF%BF%BD), and wrote the replacement into the link.
"""

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import quote

import pytest

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.deep_crawling import BFSDeepCrawlStrategy
from crawl4ai.utils import normalize_url, normalize_url_for_deep_crawl

BASE = "https://example.com/"
NORMALIZERS = [normalize_url, normalize_url_for_deep_crawl]


@pytest.mark.parametrize("normalize", NORMALIZERS)
@pytest.mark.parametrize(
    ("word", "encoding"),
    [
        ("手机", "gbk"),
        ("検索", "shift_jis"),
        ("поиск", "windows-1251"),
        ("café", "latin-1"),
    ],
)
def test_other_encodings_survive(normalize, word, encoding):
    query = f"p=1&q={quote(word, encoding=encoding)}"
    assert normalize(f"/search?{query}", BASE) == f"{BASE}search?{query}"


@pytest.mark.parametrize("normalize", NORMALIZERS)
def test_utf8_and_unencoded_values_are_unchanged(normalize):
    expected = f"{BASE}search?q=%E6%89%8B%E6%9C%BA"
    assert normalize("/search?q=%E6%89%8B%E6%9C%BA", BASE) == expected
    assert normalize("/search?q=手机", BASE) == expected


@pytest.mark.parametrize("normalize", NORMALIZERS)
def test_tracking_parameters_are_still_removed(normalize):
    href = "/search?q=%CA%D6%BB%FA&utm_source=home"
    assert normalize(href, BASE) == f"{BASE}search?q=%CA%D6%BB%FA"


@pytest.mark.asyncio
async def test_deep_crawl_requests_the_link_on_the_page():
    words = ["手机", "电脑", "相机"]
    links = [f"/search?keyword={quote(word, encoding='gbk')}" for word in words]
    items = "".join(
        f'<li><a href="{link}">{w}</a></li>' for link, w in zip(links, words)
    )
    page = f"<html><body><h1>商品分类</h1><ul>{items}</ul><p>{'欢迎选购。' * 20}</p></body></html>"
    requested = []

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            requested.append(self.path)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=gbk")
            self.end_headers()
            self.wfile.write(page.encode("gbk"))

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        async with AsyncWebCrawler(
            crawler_strategy=AsyncHTTPCrawlerStrategy()
        ) as crawler:
            await crawler.arun(
                f"http://127.0.0.1:{srv.server_address[1]}/",
                config=CrawlerRunConfig(
                    deep_crawl_strategy=BFSDeepCrawlStrategy(max_depth=1),
                    cache_mode="bypass",
                ),
            )
    finally:
        srv.shutdown()
    assert sorted(requested) == sorted(["/", *links])
