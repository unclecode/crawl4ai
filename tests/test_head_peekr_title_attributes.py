"""HeadPeekr must read a <title> that carries attributes.

Some sites write <title data-rh="true">, which get_title did
not match, so the deep-crawl head filters scored those pages without a title.
"""

import pytest

from crawl4ai.deep_crawling.filters import ContentRelevanceFilter
from crawl4ai.utils import HeadPeekr


@pytest.mark.parametrize(
    "head, expected",
    [
        ('<title data-rh="true">API pricing</title>', "API pricing"),
        ('<TITLE lang="en"\n>API pricing</TITLE>', "API pricing"),
        ("<title>API pricing</title>", "API pricing"),
        ("<titlebar>Menu</titlebar><title>API pricing</title>", "API pricing"),
        ('<meta name="description" content="none">', None),
    ],
)
def test_get_title(head, expected):
    assert HeadPeekr.get_title(f"<head>{head}</head>") == expected


@pytest.mark.asyncio
async def test_relevance_filter_scores_a_title_with_attributes(monkeypatch):
    async def peek_html(url, timeout=0.3):
        return '<head><title data-rh="true">Home insurance quotes</title></head>'

    monkeypatch.setattr(HeadPeekr, "peek_html", staticmethod(peek_html))
    relevance = ContentRelevanceFilter("insurance quotes", threshold=0.5)

    assert await relevance.apply("https://example.com/guide")
