"""Words of separate blocks stay apart inside a link or a table cell.

A line break would break up the link name or the table row there, so a space
stands in for it.
"""

import pytest

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.html2text import CustomHTML2Text
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator


def _link(inner: str) -> str:
    html = f'<a href="https://example.com/">{inner}</a>'
    return CustomHTML2Text().handle(html).strip()


def _cell(inner: str) -> str:
    html = f"<table><tr><th>A</th><th>B</th></tr><tr><td>{inner}</td><td>z</td></tr></table>"
    return CustomHTML2Text().handle(html).strip().splitlines()[-1].strip()


@pytest.mark.parametrize(
    ("inner", "expected"),
    [
        ("<h3>Title</h3><p>Text</p>", "### [Title Text](https://example.com/)"),
        (
            "<div>12 Dec</div><h3>Title</h3><span>Text</span>",
            "[12 Dec Title Text](https://example.com/)",
        ),
        (
            "<p>a</p><p><b>b</b></p><p><code>c</code></p><p><em>d</em></p>",
            "[a **b** `c` _d_](https://example.com/)",
        ),
        (
            '<div><img src="https://example.com/i.png" alt="i"></div><p>Text</p>',
            "[![i](https://example.com/i.png) Text](https://example.com/)",
        ),
        (
            "<strong><div>Title</div></strong><p>Text</p>",
            "[**Title** Text](https://example.com/)",
        ),
    ],
)
def test_blocks_in_a_link_do_not_join(inner, expected):
    assert _link(inner) == expected


@pytest.mark.parametrize(
    ("inner", "expected"),
    [
        ("<p>one</p><p>two</p>", "| one two | z |"),
        ("<div>Use</div><div><code>x</code></div>", "| Use `x` | z |"),
        (
            '<p>See</p><a href="https://example.com/">docs</a>',
            "| See [docs](https://example.com/) | z |",
        ),
    ],
)
def test_blocks_in_a_table_cell_do_not_join(inner, expected):
    assert _cell(inner) == expected


@pytest.mark.parametrize(
    ("inner", "expected"),
    [
        ("<div><p>Text</p></div>", "[Text](https://example.com/)"),
        ("<p>one</p>\n<p>two</p>", "[one two](https://example.com/)"),
        ("<span>one</span><span>two</span>", "[onetwo](https://example.com/)"),
    ],
)
def test_no_space_is_added_where_none_is_needed(inner, expected):
    assert _link(inner) == expected


def test_label_next_to_a_heading_in_a_crawled_card():
    """cleaned_html has no line break between an inline element and a heading."""
    html = (
        '<html><body><a href="/pricing"><span>12 Dec 2026</span>'
        "<h3>New pricing</h3><p>From $5.</p></a></body></html>"
    )
    cleaned = LXMLWebScrapingStrategy()._scrap("https://example.com", html)[
        "cleaned_html"
    ]
    markdown = DefaultMarkdownGenerator().generate_markdown(
        cleaned, base_url="https://example.com"
    )
    assert "[12 Dec 2026 New pricing From $5.](https://example.com/pricing)" in (
        markdown.raw_markdown
    )


def test_text_after_the_link_stays_attached():
    html = '<p>(<a href="https://example.com/"><div>Text</div></a>)</p>'
    assert CustomHTML2Text().handle(html).strip() == "([Text](https://example.com/))"
