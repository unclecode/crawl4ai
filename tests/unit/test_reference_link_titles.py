"""Reference titles must not break the generated Markdown definition."""

import pytest

from crawl4ai.html2text import CustomHTML2Text, HTML2Text


@pytest.mark.parametrize("renderer", [HTML2Text, CustomHTML2Text])
@pytest.mark.parametrize(
    "title, expected",
    [
        ("The (Blue) Guide", r"The \(Blue\) Guide"),
        ("Folder (old", r"Folder \(old"),
        ("Release) notes", r"Release\) notes"),
        ("Path\\", r"Path\\"),
        ("Literal &amp;copy;", "Literal &amp;copy;"),
        ("First&#10;&#10;Last", "First&#10;&#10;Last"),
        ("The &quot;Blue&quot; Guide", 'The "Blue" Guide'),
        ("Guide", "Guide"),
        ("", ""),
    ],
)
def test_reference_title(renderer, title, expected):
    converter = renderer(baseurl="https://example.org/")
    converter.inline_links = False
    result = converter.handle(f'<a href="/guide" title="{title}">Read</a>')

    assert "[Read][1]" in result
    assert result.strip().endswith(f"[1]: https://example.org/guide ({expected})")


def test_image_and_link_share_one_reference_with_the_same_title():
    converter = CustomHTML2Text()
    converter.inline_links = False
    result = converter.handle(
        '<img src="map.png" alt="map" title="Map (old)"> '
        '<a href="map.png" title="Map (old)">Open</a>'
    )

    assert "![map][1]" in result
    assert "[Open][1]" in result
    assert result.count(r"[1]: map.png (Map \(old\))") == 1
    assert "[2]" not in result


def test_reference_without_a_title():
    converter = CustomHTML2Text()
    converter.inline_links = False
    assert converter.handle('<a href="page">Page</a>').strip().endswith("[1]: page")


def test_inline_title_still_uses_quotes():
    result = CustomHTML2Text().handle('<a href="page" title="A (B)">Read</a>')
    assert result.strip() == r'[Read](page "A \(B\)")'
