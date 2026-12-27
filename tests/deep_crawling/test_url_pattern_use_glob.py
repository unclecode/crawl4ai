import re

import pytest

from crawl4ai.async_configs import CrawlerRunConfig
from crawl4ai.deep_crawling import BFSDeepCrawlStrategy, FilterChain, URLPatternFilter


def test_use_glob_false_compiles_regex_without_anchors_or_digit_escape():
    url_filter = URLPatternFilter(
        patterns=[r"/blog/(2024|2025)/[a-z]+"],
        use_glob=False,
    )

    assert url_filter.apply("https://example.com/blog/2024/intro") is True
    assert url_filter.apply("https://example.com/blog/2025/release") is True
    assert url_filter.apply("https://example.com/blog/2023/intro") is False
    assert url_filter.apply("https://example.com/blog/2024/123") is False


def test_use_glob_false_does_not_classify_glob_like_regex_as_prefix():
    url_filter = URLPatternFilter(
        patterns=[r"/docs/[a-z]+/*"],
        use_glob=False,
    )

    assert url_filter.apply("https://example.com/docs/intro") is True
    assert url_filter.apply("https://example.com/docs/intro///") is True
    assert url_filter.apply("https://example.com/docs/123/page") is False


def test_use_glob_false_supports_literal_dot_escape_and_reverse():
    dot_filter = URLPatternFilter(patterns=[r"\.html"], use_glob=False)
    assert dot_filter.apply("https://example.com/page.html") is True
    assert dot_filter.apply("https://example.com/pagexhtml") is False

    reversed_filter = URLPatternFilter(
        patterns=[r"/admin/(login|panel)"],
        use_glob=False,
        reverse=True,
    )
    assert reversed_filter.apply("https://example.com/admin/login") is False
    assert reversed_filter.apply("https://example.com/docs/home") is True


def test_use_glob_false_still_accepts_compiled_pattern():
    url_filter = URLPatternFilter(
        patterns=[re.compile(r"/v[12]/items")],
        use_glob=False,
    )

    assert url_filter.apply("https://example.com/v2/items") is True
    assert url_filter.apply("https://example.com/v3/items") is False


def test_use_glob_true_default_glob_behavior_unchanged():
    suffix_filter = URLPatternFilter(patterns=["*.html"])
    assert suffix_filter.apply("https://example.com/index.html") is True
    assert suffix_filter.apply("https://example.com/index.pdf") is False

    prefix_filter = URLPatternFilter(patterns=["/docs/*"])
    assert prefix_filter.apply("https://example.com/docs/guide") is True
    assert prefix_filter.apply("https://example.com/docs2/guide") is False

    glob_filter = URLPatternFilter(patterns=["*/blog/*"])
    assert glob_filter.apply("https://example.com/blog/post") is True
    assert glob_filter.apply("https://example.com/news/post") is False

    heuristic_regex_filter = URLPatternFilter(patterns=[r"^https://example\.com/v\d+/"])
    assert heuristic_regex_filter.apply("https://example.com/v1/items") is True
    assert heuristic_regex_filter.apply("https://example.com/vx/items") is False


def test_trusted_dump_load_roundtrip_preserves_use_glob_false():
    cfg = CrawlerRunConfig(
        deep_crawl_strategy=BFSDeepCrawlStrategy(
            max_depth=1,
            filter_chain=FilterChain(
                [URLPatternFilter(patterns=[r"/blog/(2024|2025)/[a-z]+"], use_glob=False)]
            ),
        )
    )
    loaded = CrawlerRunConfig.load(cfg.dump())
    loaded_filter = loaded.deep_crawl_strategy.filter_chain.filters[0]

    assert loaded_filter.use_glob is False
    assert loaded_filter.apply("https://example.com/blog/2024/intro") is True
    assert loaded_filter.apply("https://example.com/blog/2023/intro") is False


def test_use_glob_false_invalid_regex_raises_value_error_chained_from_re_error():
    with pytest.raises(ValueError, match="use_glob=False") as exc_info:
        URLPatternFilter(patterns=["*.html"], use_glob=False)
    assert isinstance(exc_info.value.__cause__, re.error)


def test_use_glob_true_invalid_heuristic_regex_still_raises_re_error():
    with pytest.raises(re.error):
        URLPatternFilter(patterns=["^[unclosed"], use_glob=True)
