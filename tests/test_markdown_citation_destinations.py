"""An escaped character belongs to the address, not to the link delimiters."""

import pytest

from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator


@pytest.mark.parametrize(
    "path",
    [
        "plain",
        "chapter)1",
        "chapter(1",
        "wiki/Paris_(Texas)",
        "walk((B))",
        "list?tags[]=first",
        "escaped%29",
    ],
)
@pytest.mark.parametrize("image", [False, True])
def test_citation_keeps_the_html_destination(path, image):
    tag = (
        f'<img src="/{path}" alt="Page">'
        if image
        else f'<a href="/{path}" title="Info">Page</a>'
    )
    html = f'<p>See {tag} next.</p><p><a href="/other">Other</a></p>'
    generator = DefaultMarkdownGenerator()
    result = generator.generate_markdown(html, base_url="https://example.org/docs/")
    label = "![Page⟨1⟩]" if image else "Page⟨1⟩"
    description = "Page" if image else "Info - Page"
    assert result.markdown_with_citations.strip() == f"See {label} next.\nOther⟨2⟩"
    assert result.references_markdown.splitlines()[-2:] == [
        f"⟨1⟩ https://example.org/{path}: {description}",
        "⟨2⟩ https://example.org/other: Other",
    ]


def test_citation_deduplicates_equivalent_escapes():
    markdown = r"[one](article\(1\)) and [two](article(1))"
    text, refs = DefaultMarkdownGenerator().convert_links_to_citations(
        markdown, "https://example.org/"
    )
    assert text == "one⟨1⟩ and two⟨1⟩"
    assert refs.strip() == "## References\n\n⟨1⟩ https://example.org/article(1): one"


def test_literal_backslash_before_escaped_parenthesis():
    text, refs = DefaultMarkdownGenerator().convert_links_to_citations(
        r"[one](dir\\\)name) [two](dir\\)"
    )
    assert text == "one⟨1⟩ two⟨2⟩"
    assert refs.splitlines()[-2:] == ["⟨1⟩ dir\\)name: one", "⟨2⟩ dir\\: two"]


def test_balanced_parentheses_title_and_non_escape():
    text, refs = DefaultMarkdownGenerator().convert_links_to_citations(
        r'Find [a](book(1) "Edition") and [b](dir\item).'
    )
    assert text == "Find a⟨1⟩ and b⟨2⟩."
    assert refs.splitlines()[-2:] == ["⟨1⟩ book(1): Edition - a", r"⟨2⟩ dir\item: b"]


@pytest.mark.parametrize(
    "example", [r"[Example](chapter\(1)", r"[Example](a\(\(b\)\))"]
)
@pytest.mark.parametrize("block", [False, True])
def test_escaped_destination_in_code_is_literal(example, block):
    code = f"<code>{example}</code>"
    if block:
        code = f"<pre>{code}</pre>"
    result = DefaultMarkdownGenerator().generate_markdown(
        code + '<p><a href="real">Real</a></p>', base_url="https://example.org/"
    )
    assert example in result.markdown_with_citations
    assert "Real⟨1⟩" in result.markdown_with_citations
    assert result.references_markdown.strip() == (
        "## References\n\n⟨1⟩ https://example.org/real: Real"
    )
