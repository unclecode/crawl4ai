import pytest

from crawl4ai.deep_crawling import URLPatternFilter


@pytest.mark.parametrize(
    "pattern, matching, other",
    [
        ("*.{png,jpg}", "/img/a.jpg", "/img/a.gif"),
        ("*/{blog,docs}/*", "/en/docs/intro", "/en/shop/intro"),
        ("/{blog,docs}/*", "/docs/intro", "/en/docs/intro"),
        ("{*.png,*/docs/*}", "/docs/intro", "/blog/intro"),
        ("*/{v{1,2},latest}/api*", "/v2/api", "/v3/api"),
        ("*/docs/**", "/docs/a/b", "/blog/a/b"),
        ("/docs/**", "/docs/a/b", "/docs2/a"),
        ("*/docs/**/api", "/docs/v1/en/api", "/docs/v1/en/guide"),
    ],
)
def test_braces_and_double_star(pattern, matching, other):
    url_filter = URLPatternFilter(patterns=pattern)
    assert url_filter.apply("https://example.com" + matching) is True
    assert url_filter.apply("https://example.com" + other) is False


def test_regex_quantifier_is_not_expanded():
    url_filter = URLPatternFilter(patterns=[r"^https://example\.com/\d{2,4}$"])
    assert url_filter.apply("https://example.com/2026") is True
    assert url_filter.apply("https://example.com/2") is False


def test_braces_without_alternatives_stay_literal():
    url_filter = URLPatternFilter(patterns=["*/{id}/*"])
    assert url_filter.apply("https://example.com/{id}/x") is True
    assert url_filter.apply("https://example.com/id/x") is False
