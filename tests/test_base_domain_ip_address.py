"""Pages served from an IP address: only links to that same address are internal."""

import pytest

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.utils import get_base_domain, is_external_url, quick_extract_links


@pytest.mark.parametrize(
    "url, expected",
    [
        ("http://192.168.1.5/", "192.168.1.5"),
        ("http://192.168.1.5:8080/a", "192.168.1.5"),
        ("http://[2001:DB8::1]/", "[2001:db8::1]"),
        ("http://[::1]:8000/a", "[::1]"),
        # Host names are unaffected, including ones made mostly of numbers
        ("http://localhost:3000/", "localhost"),
        ("https://www.shop.example.co.uk/", "example.co.uk"),
        ("https://1.2.3.example.com/", "example.com"),
    ],
)
def test_get_base_domain(url, expected):
    assert get_base_domain(url) == expected


@pytest.mark.parametrize(
    "page, link, external",
    [
        ("http://192.168.1.5/", "http://192.168.1.5/a", False),
        ("http://192.168.1.5/", "http://192.168.1.5:8080/a", False),
        ("http://192.168.1.5/", "http://10.0.1.5/a", True),
        ("http://1.2.3.4/", "http://11.2.3.4/a", True),
        ("http://192.168.1.5/", "https://example.com/", True),
        ("https://example.com/", "http://192.168.1.5/", True),
        ("http://[::1]:8000/", "http://[::1]/a", False),
        ("http://[2001:db8::1]/", "http://[2001:db8::2]/a", True),
        ("http://[::1]/", "https://example.com/", True),
    ],
)
def test_is_external_url(page, link, external):
    assert is_external_url(link, get_base_domain(page)) is external


HTML = """
<html><body>
  <a href="/relative">Relative</a>
  <a href="http://192.168.1.5/absolute">Absolute</a>
  <a href="http://10.0.1.5/other">Other host</a>
</body></html>
"""
INTERNAL = ["http://192.168.1.5/relative", "http://192.168.1.5/absolute"]
EXTERNAL = ["http://10.0.1.5/other"]


def test_prefetch_links():
    links = quick_extract_links(HTML, "http://192.168.1.5/")
    assert [link["href"] for link in links["internal"]] == INTERNAL
    assert [link["href"] for link in links["external"]] == EXTERNAL


def test_scraped_links():
    links = LXMLWebScrapingStrategy().scrap("http://192.168.1.5/", HTML).links
    assert [link.href for link in links.internal] == INTERNAL
    assert [link.href for link in links.external] == EXTERNAL
