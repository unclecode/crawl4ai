"""Default ports and trailing-dot hosts canonicalize to the bare host.

`https://example.com:443/a`, `https://example.com./a` and
`https://example.com/a` are the same page; keeping all three spellings
makes deep-crawl dedupe crawl it more than once.
"""

import pytest

from crawl4ai.utils import (
    efficient_normalize_url_for_deep_crawl,
    normalize_url,
    normalize_url_for_deep_crawl,
)

BASE = "https://example.com/"


@pytest.mark.parametrize(
    "href,expected",
    [
        ("https://EXAMPLE.com:443/a", "https://example.com/a"),
        ("https://EXAMPLE.com/a", "https://example.com/a"),
        ("http://example.com:80/a", "http://example.com/a"),
        ("https://example.com./a", "https://example.com/a"),
        ("https://example.com.:443/a", "https://example.com/a"),
        # Non-default ports and userinfo case are significant: keep both.
        ("https://example.com:8443/a", "https://example.com:8443/a"),
        ("http://example.com:443/a", "http://example.com:443/a"),
        ("https://User:Pass@EXAMPLE.com:443/a", "https://User:Pass@example.com/a"),
        ("https://[::1]:443/a", "https://[::1]/a"),
        ("https://[::1]:8443/a", "https://[::1]:8443/a"),
        # Empty and zero-padded ports name the default port too.
        ("https://example.com:/a", "https://example.com/a"),
        ("https://example.com.:/a", "https://example.com/a"),
        ("https://example.com:0443/a", "https://example.com/a"),
        ("http://example.com:0080/a", "http://example.com/a"),
        ("https://example.com:08443/a", "https://example.com:8443/a"),
        ("https://[::1]:/a", "https://[::1]/a"),
        ("https://[::1]:0443/a", "https://[::1]/a"),
    ],
)
def test_normalize_url_canonicalizes_netloc(href, expected):
    assert normalize_url(href, BASE) == expected


def test_deep_crawl_variants_agree():
    href = "https://EXAMPLE.com.:443/a"
    assert normalize_url_for_deep_crawl(href, BASE) == "https://example.com/a"
    assert efficient_normalize_url_for_deep_crawl(href, BASE) == "https://example.com/a"
