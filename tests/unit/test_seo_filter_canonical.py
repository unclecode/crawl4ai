"""Exercise the canonical component of SEOFilter without fetching a page."""

from unittest.mock import AsyncMock

import pytest

from crawl4ai.deep_crawling.filters import SEOFilter
from crawl4ai.utils import HeadPeekr


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "head, threshold, expected",
    [
        ('<link rel="canonical" href="https://example.org/docs/guide">', 0.9, True),
        ('<link href="/docs/guide" rel="CANONICAL">', 0.9, True),
        ('<link rel="canonical" href="/other">', 0.4, False),
        ('<base href="/other/"><link rel="canonical" href="guide">', 0.4, False),
        ('<link rel="alternate" href="/docs/guide">', 0.9, False),
        ('<link rel="alternate" href="/other">', 0.4, True),
        ('<link rel="canonical" href="">', 0.9, False),
        ('<link rel="canonical" href="https://[bad">', 0.4, True),
        ('<meta name="canonical" content="https://example.org/docs/guide">', 0.9, True),
    ],
)
async def test_canonical_link(monkeypatch, head, threshold, expected):
    monkeypatch.setattr(
        HeadPeekr, "peek_html", AsyncMock(return_value=f"<head>{head}</head>")
    )
    seo = SEOFilter(threshold=threshold, weights={"canonical": 1.0})

    assert await seo.apply("https://example.org/docs/guide") is expected
