"""Template contents belong to a separate fragment, not the page metadata."""

import pytest
from lxml import html

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.utils import extract_metadata_using_lxml


def test_template_does_not_mask_page_metadata():
    result = LXMLWebScrapingStrategy().scrap(
        "https://example.org/",
        """<!doctype html><html><head>
        <template>
            <title>Preview</title>
            <meta name="description" content="Preview summary">
            <meta name="keywords" content="preview">
            <meta name="author" content="Preview author">
        </template>
        <title>Article</title>
        <meta name="description" content="Article summary">
        <meta name="keywords" content="article">
        <meta name="author" content="Article author">
        </head><body><p>Visible content</p></body></html>""",
    )
    assert result.success
    assert result.metadata["title"] == "Article"
    assert result.metadata["description"] == "Article summary"
    assert result.metadata["keywords"] == "article"
    assert result.metadata["author"] == "Article author"


def test_later_template_does_not_overwrite_social_metadata():
    doc = html.document_fromstring("""<html><head>
        <meta property="og:title" content="Article">
        <meta name="twitter:title" content="Tweet">
        <meta property="article:author" content="Writer">
        <template>
            <meta property="og:title" content="Preview">
            <meta name="twitter:title" content="Preview">
            <meta property="article:author" content="Preview">
        </template>
        </head><body></body></html>""")
    before = html.tostring(doc)
    metadata = extract_metadata_using_lxml("", doc)
    assert metadata["og:title"] == "Article"
    assert metadata["twitter:title"] == "Tweet"
    assert metadata["article:author"] == "Writer"
    assert html.tostring(doc) == before


@pytest.mark.parametrize(
    "page, template, expected",
    [
        ('<meta property="og:title" content="Page">', "<title>Preview</title>", "Page"),
        (
            '<meta name="twitter:title" content="Page">',
            '<meta property="og:title" content="Preview">',
            "Page",
        ),
        ("", '<meta name="twitter:title" content="Preview">', None),
        ("<title>Page</title>", "<title>Preview</title>", "Page"),
    ],
)
def test_title_fallback_skips_body_templates(page, template, expected):
    markup = (
        f"<html><head>{page}</head>"
        f"<body><template>{template}</template></body></html>"
    )
    assert extract_metadata_using_lxml(markup)["title"] == expected


def test_excluding_head_does_not_restore_metadata_from_the_source():
    result = LXMLWebScrapingStrategy().scrap(
        "https://example.org/",
        "<html><head><template><title>Preview</title></template>"
        "<title>Article</title></head><body><p>Visible content</p></body></html>",
        excluded_tags=["head"],
    )
    assert result.success
    assert result.metadata == {}
