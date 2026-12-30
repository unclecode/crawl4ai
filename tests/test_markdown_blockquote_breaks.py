import pytest

from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator


@pytest.mark.parametrize("depth", [0, 1, 2, 3])
def test_consecutive_line_breaks_keep_blockquote_depth(depth):
    html = (
        "<blockquote>" * depth
        + "<p>First paragraph<br><br>Second paragraph</p>"
        + "</blockquote>" * depth
    )
    result = DefaultMarkdownGenerator().generate_markdown(html)

    quote_prefix = ">" * depth + " " if depth else ""
    first, blank, second = result.raw_markdown.rstrip().splitlines()
    assert first.endswith("First paragraph  ")
    assert blank == f"{quote_prefix}  "
    assert second == f"{quote_prefix}Second paragraph"
