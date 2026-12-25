"""
fit_html must keep the text that follows an element it removes.

lxml stores that text in the element's .tail, so removing the element removes
the text too. preprocess_html_for_schema() did this for the tags it strips (an
<svg> icon in front of a price) and for repeated elements (the second
<i class="icon"></i> on the page). Blanks count too: without them the words
around the element are joined.
"""

import json

import pytest

from crawl4ai import (
    AsyncWebCrawler,
    CacheMode,
    CrawlerRunConfig,
    RegexExtractionStrategy,
)
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.utils import preprocess_html_for_schema

ICON = '<i class="icon"></i>'
BLANK = '<span class="w"> </span>'
BUTTON = '<button class="buy">Add to cart</button>'


def fit(body):
    return preprocess_html_for_schema(f"<html><body>{body}</body></html>")


@pytest.mark.parametrize(
    "removed",
    [
        "<script>var gone;</script>",
        "<style>.gone{}</style>",
        "<noscript>gone</noscript>",
        '<iframe src="/gone"></iframe>',
        "<canvas>gone</canvas>",
        '<svg><path d="gone"/></svg>',
        '<video src="/gone"></video>',
        '<audio src="/gone"></audio>',
        '<map name="gone"></map>',
    ],
)
def test_text_after_a_removed_tag_is_kept(removed):
    assert fit(f"<p>Before {removed}after <b>it</b>.</p>") == (
        "<html><body><p>Before after <b>it</b>.</p></body></html>"
    )


def test_text_after_every_icon_in_a_row_is_kept():
    out = fit("<p><svg></svg> 12 <svg><svg></svg></svg><svg></svg> 34</p>")

    assert "<svg" not in out
    assert out.split("<p>")[1].split("</p>")[0].split() == ["12", "34"]


def test_text_after_a_removed_tag_follows_the_element_before_it():
    assert fit("<p><b>Bold</b><svg></svg> after</p>") == (
        "<html><body><p><b>Bold</b> after</p></body></html>"
    )


def test_text_inside_a_removed_tag_is_not_kept():
    assert fit("<p>Before <svg><script>gone</script>gone</svg>after</p>") == (
        "<html><body><p>Before after</p></body></html>"
    )


def test_text_after_a_repeated_element_is_kept():
    items = f"<li>{ICON} One</li><li>{ICON} Two</li><li>{ICON} Three</li>"

    assert items in fit(f"<ul>{items}</ul>")


def test_texts_around_a_repeated_separator_are_not_joined():
    # Dropping only the element would turn the last two into "b@x.comc@x.com".
    body = '<p>a@x.com<br class="sep">b@x.com<br class="sep">c@x.com</p>'

    assert body in fit(body)


def test_a_repeated_element_without_text_after_it_is_still_dropped():
    out = fit(f"<div>{BUTTON}\n<p>One</p>{BUTTON} <p>Two</p>{BUTTON}</div>")

    assert out.count(BUTTON) == 1
    assert "<p>One</p>" in out
    assert "<p>Two</p>" in out


@pytest.mark.parametrize(
    "body, expected",
    [
        # Blanks after the element, with a tag, text or nothing in front of it.
        (f"<b>Two</b>{ICON} <b>words</b>", "<b>Two</b> <b>words</b>"),
        (f"Two{ICON} <b>words</b>", "Two <b>words</b>"),
        (f"<b>Two</b><a>{ICON} <b>words</b></a>", "<b>Two</b><a> <b>words</b></a>"),
        # Blanks in the element.
        (f"<b>Two</b>{BLANK}<b>words</b>", "<b>Two</b> <b>words</b>"),
        (f"<b>Two</b>{BUTTON}<b>words</b>", "<b>Two</b> <b>words</b>"),
        # No blanks, so none may be added.
        (f"<b>One</b>{ICON}<b>word</b>", "<b>One</b><b>word</b>"),
    ],
)
def test_dropping_a_repeated_element_does_not_join_or_split_words(body, expected):
    out = fit(f"<p>{ICON}{BLANK}{BUTTON}</p><p>{body}</p>")

    assert out.endswith(f"<p>{expected}</p></body></html>")


def test_blanks_do_not_pile_up_where_repeated_elements_are_dropped():
    indent = "\n" + " " * 12
    body = f"<b>A</b>{ICON}{indent}{ICON}{indent}<b>B</b> {ICON} <b>C</b>"

    assert "<p><b>A</b>\n<b>B</b> <b>C</b></p>" in fit(f"<p>{ICON}</p><p>{body}</p>")


@pytest.mark.asyncio
async def test_regex_extraction_finds_values_after_icons():
    # RegexExtractionStrategy reads fit_html unless told otherwise.
    html = (
        "<html><body><ul>"
        '<li><i class="icon"></i> sales@example.com</li>'
        '<li><i class="icon"></i> support@example.com</li>'
        "<li><svg></svg> press@example.com</li>"
        "</ul></body></html>"
    )
    config = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        extraction_strategy=RegexExtractionStrategy(
            pattern=RegexExtractionStrategy.Email
        ),
    )
    async with AsyncWebCrawler(crawler_strategy=AsyncHTTPCrawlerStrategy()) as crawler:
        result = await crawler.arun(f"raw:{html}", config=config)

    assert result.success
    assert [match["value"] for match in json.loads(result.extracted_content)] == [
        "sales@example.com",
        "support@example.com",
        "press@example.com",
    ]
