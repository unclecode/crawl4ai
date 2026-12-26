"""ContentRelevanceFilter must rank a page higher the more it covers the query."""

import pytest

from crawl4ai.deep_crawling import filters
from crawl4ai.deep_crawling.filters import ContentRelevanceFilter

DOC_LENGTH = 60


def _score(query: str, *matches: str) -> float:
    """Score a document of fixed length, so only the matching terms differ."""
    words = list(matches) + ["filler"] * (DOC_LENGTH - len(matches))
    return ContentRelevanceFilter(query, threshold=1.0)._bm25(" ".join(words))


def test_score_grows_with_each_mention():
    scores = [_score("python", *["python"] * n) for n in (0, 1, 2, 5, 20)]
    assert scores[0] == 0
    assert scores == sorted(set(scores))


def test_covering_more_query_terms_scores_higher():
    assert _score("python async", "python", "async") > _score("python async", "python")


def test_repeating_one_term_does_not_outweigh_covering_both():
    repeated = _score("python async", *["python"] * 20)
    assert _score("python async", "python", "async", "python", "async") > repeated


@pytest.mark.asyncio
async def test_page_about_the_query_passes_where_a_passing_mention_does_not(monkeypatch):
    about = (
        "<head><title>Python tutorial</title>"
        '<meta name="description" content="Learn python with python examples">'
        '<meta name="keywords" content="python, python tutorial"></head>'
    )
    mention = (
        "<head><title>Company news</title>"
        '<meta name="description" content="We moved a script to python last week"></head>'
    )
    pages = {"https://x.test/about": about, "https://x.test/mention": mention}

    async def peek_html(url):
        return pages[url]

    monkeypatch.setattr(filters.HeadPeekr, "peek_html", peek_html)
    relevance = ContentRelevanceFilter("python", threshold=1.7)
    assert await relevance.apply("https://x.test/about")
    assert not await relevance.apply("https://x.test/mention")
