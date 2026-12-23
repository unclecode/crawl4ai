"""A malformed URL should not discard the rest of a page (#2792)."""

import pytest

from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator


@pytest.mark.parametrize(
    "element, inline_links",
    [
        ('<a href="//[broken">Calendar</a>', True),
        ('<a href="//[broken">Calendar</a>', False),
        ('<img src="https://[notanip]/photo" alt="Calendar">', True),
    ],
)
def test_bad_url_preserves_page_and_neighboring_link(element, inline_links):
    html = f'<p>Before {element} after. See <a href="guide">Guide</a>.</p>'
    result = DefaultMarkdownGenerator().generate_markdown(
        html,
        base_url="https://example.org/docs/",
        html2text_options={"inline_links": inline_links},
    )

    assert "Before" in result.raw_markdown and "after" in result.raw_markdown
    assert "Calendar" in result.raw_markdown
    assert "https://example.org/docs/guide" in result.raw_markdown
    assert not result._generation_failed


def test_malformed_citation_does_not_discard_other_references():
    text, refs = DefaultMarkdownGenerator().convert_links_to_citations(
        "[Calendar](ftp://[broken/file) and [Guide](guide)", "https://example.org/"
    )

    assert "Calendar" in text
    assert "ftp://[broken/file" in refs
    assert "https://example.org/guide" in refs
