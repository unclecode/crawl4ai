import pytest

from crawl4ai.html2text import CustomHTML2Text


@pytest.mark.parametrize(
    "label",
    ["https://example.org", '<img src="logo.png" alt="https://example.org">'],
)
@pytest.mark.parametrize("inline", [True, False])
def test_url_label_keeps_anchor_title(label, inline):
    converter = CustomHTML2Text()
    converter.inline_links = inline
    converter.images_to_alt = label.startswith("<img")
    result = converter.handle(
        f'<a href="https://example.org" title="Project home">{label}</a>'
    )

    if inline:
        assert (
            result.strip()
            == '[https://example.org](https://example.org "Project home")'
        )
    else:
        assert result.strip().splitlines() == [
            "[https://example.org][1]",
            "",
            "   [1]: https://example.org (Project home)",
        ]


@pytest.mark.parametrize("title", ["", ' title=""', ' title=" "'])
def test_url_label_without_a_title_still_uses_autolink(title):
    html = f'<a href="https://example.org"{title}>https://example.org</a>'
    assert CustomHTML2Text().handle(html).strip() == "<https://example.org>"
