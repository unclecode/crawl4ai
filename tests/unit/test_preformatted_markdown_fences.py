"""Preformatted HTML survives a CommonMark round trip as one code block."""

from html import escape

import pytest
from markdown_it import MarkdownIt

from crawl4ai.html2text import CustomHTML2Text
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

PARSER = MarkdownIt("commonmark")


@pytest.mark.parametrize(
    ("snippet", "language", "entity_encoded", "markup"),
    [
        ("plain pre", "", False, "```"),
        ("def add(x, y):\n    return x + y", "python", False, "```"),
        ("Use a `literal` token.", "", False, "```"),
        ("# Example\n```\nplain content\n```\n# End", "markdown", False, "````"),
        ("    ```python\n    x = 1\n    ```", "markdown", False, "````"),
        ("Text\n````python\nprint('hi')\n````\nEnd", "markdown", False, "`````"),
        ("Markdown\n```\nChunk split\n```", "markdown", True, "````"),
    ],
)
def test_pre_contents_survive_markdown_generation(
    snippet, language, entity_encoded, markup
):
    content = escape(snippet)
    if entity_encoded:
        content = content.replace("```", "`&#96;`")
    html = (
        "<p>Before.</p>"
        f'<pre data-language="{language}"><code>{content}</code></pre>'
        "<p>After.</p>"
    )

    result = DefaultMarkdownGenerator().generate_markdown(html)
    tokens = PARSER.parse(result.raw_markdown)
    assert [token.content for token in tokens if token.type == "inline"] == [
        "Before.",
        "After.",
    ]
    fences = [token for token in tokens if token.type == "fence"]
    assert len(fences) == 1
    assert fences[0].content == snippet + "\n"
    assert fences[0].info == language
    assert fences[0].markup == markup


def test_preformatted_block_is_written_to_custom_output():
    output = []
    converter = CustomHTML2Text(out=output.append)
    converter.feed("<p>Before.</p><pre>Markdown\n`")
    converter.feed("``\nexample\n```</pre><p>After.</p>")
    converter.finish()

    tokens = PARSER.parse("".join(output))
    assert [token.content for token in tokens if token.type == "fence"] == [
        "Markdown\n```\nexample\n```\n"
    ]
    assert [token.content for token in tokens if token.type == "inline"] == [
        "Before.",
        "After.",
    ]


def test_unclosed_pre_is_flushed_before_reusing_converter():
    converter = CustomHTML2Text()
    first = converter.handle("<pre>Markdown\n```")
    second = converter.handle("<p>After.</p>")

    assert [
        token.content for token in PARSER.parse(first) if token.type == "fence"
    ] == ["Markdown\n```\n"]
    assert PARSER.render(second) == "<p>After.</p>\n"


def test_unclosed_preserved_content_stays_inside_pre_on_close():
    converter = CustomHTML2Text()
    converter.update_params(preserve_tags=["div"])
    first = converter.handle("<pre>Example<div>\n```\ntail")

    tokens = PARSER.parse(first)
    assert [token.type for token in tokens] == ["fence"]
    assert tokens[0].content == "Example\n<div>\n```\ntail\n\n"
    assert PARSER.render(converter.handle("<p>After.</p>")) == "<p>After.</p>\n"
