"""Preserve the line boundaries of HTML definition lists in Markdown."""

import pytest

from crawl4ai.html2text import CustomHTML2Text, HTML2Text


@pytest.mark.parametrize(
    "html, expected",
    [
        (
            "<dl><dt>North</dt><dd>Warm</dd><dd>Sunny</dd></dl>",
            "\n\nNorth\n    Warm\n    Sunny\n",
        ),
        (
            "<dl><dt>North</dt><dd>Warm<dd>Sunny</dl>",
            "\n\nNorth\n    Warm\n    Sunny\n",
        ),
        (
            "<dl><dt>North<dd>Warm<dt>South<dd>Cool</dl>",
            "\n\nNorth\n    Warm\n\nSouth\n    Cool\n",
        ),
        (
            "<dl>\n  <dt>North</dt>\n  <dd>Warm</dd>\n"
            "  <!-- separator -->\n  <dd>Sunny</dd>\n</dl>",
            "\n\nNorth\n    Warm\n    Sunny\n",
        ),
        (
            "<dl><dt>North</dt><dd>Warm</dd></dl>",
            "\n\nNorth\n    Warm\n",
        ),
        (
            "<dl><dt>North</dt><dd>Warm</dd><dt>South</dt><dd>Cool</dd></dl>",
            "\n\nNorth\n    Warm\n\nSouth\n    Cool\n",
        ),
        (
            "<dl><dt>North</dt><dt>NE</dt><dd>Warm</dd></dl>",
            "\n\nNorth\n\n\nNE\n    Warm\n",
        ),
        (
            "<dl><dt>North</dt><dd>Warm<br></dd><dd>Sunny</dd></dl>",
            "\n\nNorth\n    Warm  \n    Sunny\n",
        ),
        (
            "<p>Forecast</p><ul><li>Warm</li><li>Sunny</li></ul>",
            "Forecast\n  * Warm\n  * Sunny\n\n\n",
        ),
    ],
    ids=[
        "adjacent-descriptions",
        "omitted-description-end-tags",
        "omitted-term-and-description-end-tags",
        "whitespace-and-comment",
        "one-term-and-description",
        "separate-term-description-pairs",
        "several-terms-one-description",
        "existing-line-break",
        "unordered-list",
    ],
)
def test_markdown_definition_lists(html, expected):
    parser = CustomHTML2Text(bodywidth=0)
    parser.update_params(single_line_break=True, mark_code=True)

    assert parser.handle(html) == expected


@pytest.mark.parametrize(
    "first_description, expected",
    [
        ("Warm", "\n\nNorth\n    Warm\n    Sunny\n"),
        ("Warm<br>", "\n\nNorth\n    Warm  \n    Sunny\n"),
    ],
)
def test_definition_list_with_custom_output(first_description, expected):
    output = []
    parser = HTML2Text(out=output.append, bodywidth=0)
    parser.handle(f"<dl><dt>North</dt><dd>{first_description}</dd><dd>Sunny</dd></dl>")

    assert "".join(output) == expected
