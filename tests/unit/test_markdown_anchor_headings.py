import pytest

from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator


def test_headings_in_named_anchors_keep_their_levels_and_line_breaks():
    html = (
        "<h1>Guide</h1>"
        '<a id="install"><h2>Install</h2></a>'
        '<a name="details"><h3>Details</h3></a>'
        "<p>Next</p>"
    )
    result = DefaultMarkdownGenerator().generate_markdown(html)

    assert result.raw_markdown.splitlines() == [
        "# Guide",
        "## Install",
        "### Details",
        "Next",
    ]


@pytest.mark.parametrize(
    "skip_internal_links, expected",
    [
        (True, "## Setup"),
        (False, "## [Setup](https://example.org/guide#setup)"),
    ],
)
def test_fragment_link_around_heading(skip_internal_links, expected):
    generator = DefaultMarkdownGenerator(
        options={"skip_internal_links": skip_internal_links}
    )
    result = generator.generate_markdown(
        '<a href="#setup"><h2>Setup</h2></a>', base_url="https://example.org/guide"
    )

    assert result.raw_markdown.strip() == expected
