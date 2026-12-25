"""Unit tests for LinkPreview._filter_links deduplication and max_links ordering."""

from crawl4ai.async_configs import LinkPreviewConfig
from crawl4ai.link_preview import LinkPreview
from crawl4ai.models import Link, Links


def test_filter_links_deduplicates_before_applying_max_links():
    links = Links(
        internal=[
            Link(href="https://example.com/nav"),
            Link(href="https://example.com/nav"),
            Link(href="https://example.com/nav"),
            Link(href="https://example.com/article-1"),
            Link(href="https://example.com/article-2"),
            Link(href="https://example.com/article-3"),
        ],
        external=[],
    )
    config = LinkPreviewConfig(
        include_internal=True,
        include_external=False,
        max_links=3,
    )

    result = LinkPreview()._filter_links(links, config)

    assert result == [
        "https://example.com/nav",
        "https://example.com/article-1",
        "https://example.com/article-2",
    ]


def test_filter_links_deduplicates_across_internal_and_external():
    links = Links(
        internal=[
            Link(href="https://example.com/a"),
            Link(href="https://example.com/a"),
        ],
        external=[
            Link(href="https://example.com/a"),
            Link(href="https://other.example/b"),
            Link(href="https://other.example/c"),
        ],
    )
    config = LinkPreviewConfig(
        include_internal=True,
        include_external=True,
        max_links=2,
    )

    result = LinkPreview()._filter_links(links, config)

    assert result == [
        "https://example.com/a",
        "https://other.example/b",
    ]


def test_filter_links_respects_patterns_before_dedup_and_limit():
    links = Links(
        internal=[
            Link(href="https://example.com/skip"),
            Link(href="https://example.com/docs/1"),
            Link(href="https://example.com/docs/1"),
            Link(href="https://example.com/docs/2"),
            Link(href="https://example.com/docs/3"),
        ],
        external=[],
    )
    config = LinkPreviewConfig(
        include_internal=True,
        include_external=False,
        include_patterns=["*/docs/*"],
        max_links=2,
    )

    result = LinkPreview()._filter_links(links, config)

    assert result == [
        "https://example.com/docs/1",
        "https://example.com/docs/2",
    ]
