import pytest
from markdown_it import MarkdownIt

from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

md = MarkdownIt("commonmark")


def links_in(markdown):
    found = []
    for token in md.parse(markdown):
        for child in token.children or []:
            if child.type == "link_open":
                found.append(child.attrGet("href"))
            elif child.type == "image":
                found.append(child.attrGet("src"))
    return found


@pytest.mark.parametrize(
    ("html", "expected_raw", "expected_href"),
    [
        (
            '<a href="https://example.org/my file.pdf">Report</a>',
            "[Report](https://example.org/my%20file.pdf)",
            "https://example.org/my%20file.pdf",
        ),
        (
            '<a href="/files/my report.pdf">Report</a>',
            "[Report](https://example.org/files/my%20report.pdf)",
            "https://example.org/files/my%20report.pdf",
        ),
        (
            '<img src="/img/my pic.png" alt="Pic">',
            "![Pic](https://example.org/img/my%20pic.png)",
            "https://example.org/img/my%20pic.png",
        ),
        (
            '<a href="https://example.org/a b" title="T">Report</a>',
            '[Report](https://example.org/a%20b "T")',
            "https://example.org/a%20b",
        ),
    ],
)
def test_inline_destination_with_whitespace_stays_a_link(html, expected_raw, expected_href):
    result = DefaultMarkdownGenerator().generate_markdown(html, base_url="https://example.org/")

    assert result.raw_markdown.strip() == expected_raw
    assert links_in(result.raw_markdown) == [expected_href]


def test_link_with_space_gets_a_citation():
    html = '<a href="https://example.org/my file.pdf">Report</a>'
    result = DefaultMarkdownGenerator().generate_markdown(html, base_url="https://example.org/")

    assert result.markdown_with_citations.strip() == "Report⟨1⟩"
    assert "⟨1⟩ https://example.org/my%20file.pdf: Report" in result.references_markdown


@pytest.mark.parametrize(
    ("html", "expected_href"),
    [
        ('<a href="https://example.org/my file.pdf">Report</a>', "https://example.org/my%20file.pdf"),
        ('<img src="/img/my pic.png" alt="Pic">', "https://example.org/img/my%20pic.png"),
    ],
)
def test_reference_destination_with_space_stays_a_link(html, expected_href):
    result = DefaultMarkdownGenerator(options={"inline_links": False}).generate_markdown(
        html, base_url="https://example.org/"
    )

    assert f"[1]: {expected_href}" in result.raw_markdown
    assert links_in(result.raw_markdown) == [expected_href]


def test_destinations_without_whitespace_are_unchanged():
    html = (
        '<a href="https://example.org/a%20b">A</a> '
        '<a href="https://example.org/a(b)">B</a> '
        '<img src="https://example.org/p.png" alt="P">'
    )
    result = DefaultMarkdownGenerator().generate_markdown(html)

    assert result.raw_markdown.strip() == (
        "[A](https://example.org/a%20b) "
        "[B](https://example.org/a\\(b\\)) "
        "![P](https://example.org/p.png)"
    )
