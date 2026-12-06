from crawl4ai.deep_crawling.filters import ContentTypeFilter


def test_custom_ext_map_allows_mapped_and_rejects_unmapped_extensions():
    content_filter = ContentTypeFilter(
        allowed_types=["text/markdown"],
        ext_map={"md": "text/markdown", "rst": "text/x-rst"},
    )

    assert content_filter.apply("https://example.com/README.md") is True
    assert content_filter.apply("https://example.com/README.md?v=1#top") is True
    assert content_filter.apply("https://example.com/guide.rst") is False
    assert content_filter.apply("https://example.com/index.html") is False


def test_custom_ext_map_overrides_default_mime_map():
    content_filter = ContentTypeFilter(
        allowed_types=["text/html"],
        ext_map={"custom": "text/html"},
    )

    assert content_filter.apply("https://example.com/page.custom") is True
    assert content_filter.apply("https://example.com/page.html") is False


def test_custom_ext_map_normalizes_case_and_leading_dot():
    content_filter = ContentTypeFilter(
        allowed_types=["TEXT/MARKDOWN"],
        ext_map={".MD": "Text/Markdown"},
    )

    assert content_filter.apply("https://example.com/doc.md") is True
    assert content_filter.apply("https://example.com/DOC.MD") is True
    assert content_filter.apply("https://example.com/doc.txt") is False


def test_empty_ext_map_rejects_extensions_while_allowing_extensionless_urls():
    content_filter = ContentTypeFilter(
        allowed_types=["text/html"],
        ext_map={},
    )

    assert content_filter.apply("https://example.com/page.html") is False
    assert content_filter.apply("https://example.com/docs/") is True


def test_none_ext_map_falls_back_to_default_mime_map():
    content_filter = ContentTypeFilter(
        allowed_types=["text/html"],
        ext_map=None,
    )

    assert content_filter.apply("https://example.com/page.html") is True
    assert content_filter.apply("https://example.com/file.pdf") is False


def test_check_extension_false_still_allows_all_with_custom_ext_map():
    content_filter = ContentTypeFilter(
        allowed_types=["text/markdown"],
        check_extension=False,
        ext_map={"md": "text/markdown"},
    )

    assert content_filter.apply("https://example.com/file.pdf") is True
