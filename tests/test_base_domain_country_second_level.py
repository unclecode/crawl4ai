"""Sites under a country's second-level domain (bel.tr, go.jp) are separate sites."""

import pytest

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.utils import get_base_domain, quick_extract_links

PAGE = "https://www.ankara.bel.tr/"
HTML = """<html><body>
<a href="/haberler">Haberler</a>
<a href="https://e.ankara.bel.tr/giris">E-Belediye</a>
<a href="https://www.izmir.bel.tr/">İzmir</a>
</body></html>"""


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://www.ankara.bel.tr/", "ankara.bel.tr"),
        ("https://e.ankara.bel.tr:8443/giris", "ankara.bel.tr"),
        ("https://okul.meb.k12.tr/", "meb.k12.tr"),
        ("https://www.mofa.go.jp/", "mofa.go.jp"),
        ("https://www.korea.go.kr/", "korea.go.kr"),
        ("https://www.example.me.kr/", "example.me.kr"),
        # Already handled, or ordinary sites that share one of the labels
        ("https://www.meb.gov.tr/", "meb.gov.tr"),
        ("https://www.bel.tr/", "bel.tr"),
        ("https://navigator.web.de/", "web.de"),
        ("https://blog.example.tr/", "example.tr"),
        ("https://docs.info.com/", "info.com"),
    ],
)
def test_get_base_domain(url, expected):
    assert get_base_domain(url) == expected


def test_prefetch_links_split_sites():
    links = quick_extract_links(HTML, PAGE)
    assert [link["href"] for link in links["internal"]] == [
        "https://www.ankara.bel.tr/haberler",
        "https://e.ankara.bel.tr/giris",
    ]
    assert [link["href"] for link in links["external"]] == ["https://www.izmir.bel.tr/"]


def test_exclude_external_links_drops_other_site():
    result = LXMLWebScrapingStrategy().scrap(PAGE, HTML, exclude_external_links=True)
    assert "izmir.bel.tr" not in result.cleaned_html
    assert "e.ankara.bel.tr" in result.cleaned_html
