"""HeadPeekr must read a meta content value up to the quote that opened it.

An apostrophe inside content="..." ended the value, so ContentRelevanceFilter
and SEOFilter scored "Don't overpay ..." as the single word "Don".
"""

import pytest

from crawl4ai.deep_crawling.filters import ContentRelevanceFilter
from crawl4ai.utils import HeadPeekr

DESCRIPTION = "Don't overpay: compare insurance quotes and discounts from local agents."


@pytest.mark.parametrize(
    "tag, expected",
    [
        (f'<meta name="description" content="{DESCRIPTION}">', DESCRIPTION),
        (
            """<meta name='description' content='The "best" quotes'>""",
            'The "best" quotes',
        ),
        (f'<meta content="{DESCRIPTION}" name="description"/>', DESCRIPTION),
        ("<meta name='description' content='Plain text'>", "Plain text"),
        ('<meta name="description" content="">', ""),
    ],
)
def test_meta_content_ends_at_its_own_quote(tag, expected):
    assert HeadPeekr.extract_meta_tags(f"<head>{tag}</head>") == {
        "description": expected
    }


@pytest.mark.asyncio
async def test_relevance_filter_scores_the_whole_description(monkeypatch):
    async def peek_html(url, timeout=0.3):
        return (
            "<head><title>Guide</title>"
            f'<meta name="description" content="{DESCRIPTION}"></head>'
        )

    monkeypatch.setattr(HeadPeekr, "peek_html", staticmethod(peek_html))
    relevance = ContentRelevanceFilter("insurance quotes discounts", threshold=0.5)

    assert await relevance.apply("https://example.com/guide")
