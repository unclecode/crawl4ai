"""The text of a link keeps the words of separate blocks apart."""

import pytest

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.utils import quick_extract_links


@pytest.mark.parametrize(
    "inner, expected",
    [
        ("<span>12 Dec 2026</span><h3>New pricing</h3><p>From $5.</p>", "12 Dec 2026 New pricing From $5."),
        ("<div><div>Alice</div></div>Editor", "Alice Editor"),
        ("Annual<br>report", "Annual report"),
        ("<h3>Title</h3><!-- card --><p>Text</p>", "Title Text"),
        ("<h3>Title</h3><img src='/i.png'><b>Text</b>", "Title Text"),
        # text that is not next to a block is not changed
        ("quick<b>start</b>", "quickstart"),
        ("<p>quick<b>start</b><!-- x -->er</p>", "quickstarter"),
        ("<h3>Title</h3>\n<p>Text</p>", "Title\nText"),
        ("<p> Text </p>", "Text"),
        ("<div><img src='/i.png'></div>", ""),
    ],
)
def test_link_text(inner, expected):
    html = f"<html><body><a href='/card'>{inner}</a> after</body></html>"

    scraped = LXMLWebScrapingStrategy().scrap("https://example.com/", html)
    assert [link.text for link in scraped.links.internal] == [expected]

    quick = quick_extract_links(html, "https://example.com/")
    assert [link["text"] for link in quick["internal"]] == [expected]
