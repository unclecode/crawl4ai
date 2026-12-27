"""KeywordRelevanceScorer must match keywords in percent-encoded URLs."""

import pytest

from crawl4ai.deep_crawling.scorers import KeywordRelevanceScorer
from crawl4ai.utils import normalize_url_for_deep_crawl


@pytest.mark.parametrize(
    ("keyword", "url"),
    [
        ("diseño", "https://example.com/dise%C3%B1o-web/"),
        ("diseño", "https://example.com/dise%c3%b1o-web/"),
        ("ÑANDÚ", "https://example.com/%C3%B1and%C3%BA/"),
        ("сообщество", "https://example.com/%D0%A1%D0%BE%D0%BE%D0%B1%D1%89%D0%B5%D1%81%D1%82%D0%B2%D0%BE/"),
        ("教育", "https://example.com/wiki/%E6%95%99%E8%82%B2"),
        ("machine learning", "https://example.com/machine%20learning"),
    ],
)
def test_keyword_matches_percent_encoded_url(keyword, url):
    assert KeywordRelevanceScorer([keyword]).score(url) == 1.0


def test_keyword_matches_query_encoded_by_the_deep_crawl_normalizer():
    """The normalizer percent-encodes the query even when the page does not."""
    url = normalize_url_for_deep_crawl("/blog?tag=diseño", "https://example.com/")

    assert url == "https://example.com/blog?tag=dise%C3%B1o"
    assert KeywordRelevanceScorer(["diseño"]).score(url) == 1.0


@pytest.mark.parametrize(
    ("keyword", "url", "expected"),
    [
        # Keywords that match the URL as given still match.
        ("diseño", "https://example.com/diseño-web/", 1.0),
        ("dise%C3%B1o", "https://example.com/dise%C3%B1o-web/", 1.0),
        ("100%", "https://example.com/100%", 1.0),
        ("diseño", "https://example.com/contacto/", 0.0),
    ],
)
def test_other_matches_do_not_change(keyword, url, expected):
    assert KeywordRelevanceScorer([keyword]).score(url) == expected


def test_case_sensitive_match_in_percent_encoded_url():
    scorer = KeywordRelevanceScorer(["Ñandú"], case_sensitive=True)

    assert scorer.score("https://example.com/%C3%91and%C3%BA/") == 1.0
    assert scorer.score("https://example.com/%C3%B1and%C3%BA/") == 0.0


def test_keyword_found_in_both_forms_counts_once():
    scorer = KeywordRelevanceScorer(["web", "diseño", "python", "java"])

    assert scorer.score("https://example.com/dise%C3%B1o-web/") == 0.5
