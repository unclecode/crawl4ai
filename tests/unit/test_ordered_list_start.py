"""Ordered lists keep the numbers the page shows (<ol start="N">)."""

import pytest

from crawl4ai.content_filter_strategy_lxml import PruningContentFilterLXML
from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

URL = "https://example.com/docs/"

# A numbered procedure split by code blocks, as GitHub, Sphinx and others render it.
STEPS = (
    "<ol><li>Clone the repo</li></ol><pre><code>git clone x</code></pre>"
    '<ol start="2"><li>Install it</li></ol><p>Then:</p>'
    '<ol start="3"><li>Run setup</li><li>Reboot</li></ol>'
)


def _markdown(body, **kwargs):
    cleaned = (
        LXMLWebScrapingStrategy()
        .scrap(URL, f"<html><body>{body}</body></html>")
        .cleaned_html
    )
    return DefaultMarkdownGenerator(**kwargs).generate_markdown(cleaned, base_url=URL)


def _lines(markdown):
    return [line.strip() for line in markdown.splitlines() if line.strip()]


def test_split_procedure_keeps_step_numbers():
    lines = _lines(_markdown(STEPS).raw_markdown)
    assert [line for line in lines if line[0].isdigit()] == [
        "1. Clone the repo",
        "2. Install it",
        "3. Run setup",
        "4. Reboot",
    ]


def test_fit_markdown_keeps_step_numbers():
    result = _markdown(STEPS, content_filter=PruningContentFilterLXML(threshold=0.0))
    assert "3. Run setup" in _lines(result.fit_markdown)
    assert "4. Reboot" in _lines(result.fit_markdown)


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        # Without the blank line CommonMark reads "3. a" as more paragraph text.
        ('<p>Then:</p><ol start="3"><li>a</li></ol>', "Then:\n\n  3. a"),
        (
            '<ul><li><p>x</p><ol start="3"><li>a</li></ol></li></ul>',
            "  * x\n\n    3. a",
        ),
        ('<ol start="3"><li>a</li></ol>', "  3. a"),
        # Children line up with the text after a wider marker ("10. ").
        (
            '<ol start="10"><li>parent<ul><li>child</li></ul></li></ol>',
            "  10. parent\n      * child",
        ),
        (
            '<ol start="9"><li>a<ul><li>b</li></ul></li><li>c<ul><li>d</li></ul></li></ol>',
            "  9. a\n     * b\n  10. c\n      * d",
        ),
        (
            f"<ol>{'<li>a</li>' * 9}<li>b<ul><li>c</li></ul></li></ol>",
            "\n".join(f"  {n}. a" for n in range(1, 10)) + "\n  10. b\n      * c",
        ),
        (
            "<ol><li>a<ol><li>b</li></ol></li><li>c</li></ol>",
            "  1. a\n     1. b\n  2. c",
        ),
        (
            '<ol><li>a<ol><li>b<ol start="2"><li>c</li></ol></li></ol></li></ol>',
            "  1. a\n     1. b\n\n        2. c",
        ),
        # Without nesting, lists that start at 1 are written as before.
        ("<p>Then:</p><ol><li>a</li></ol>", "Then:\n  1. a"),
        ('<p>Then:</p><ol start="1"><li>a</li></ol>', "Then:\n  1. a"),
        ("<p>Then:</p><ol start><li>a</li></ol>", "Then:\n  1. a"),
        ('<p>Then:</p><ol start="x"><li>a</li></ol>', "Then:\n  1. a"),
        ('<p>Then:</p><ul start="3"><li>a</li></ul>', "Then:\n  * a"),
    ],
)
def test_list_start_layout(body, expected):
    assert _markdown(body).raw_markdown.rstrip() == expected
