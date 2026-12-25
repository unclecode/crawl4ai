import pytest

from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

IMAGE = '<img src="cover.png" width="60" alt="Guide">'
RAW_IMAGE = "<img src='cover.png' width='60' alt='Guide' />"


def render(html, **options):
    return (
        DefaultMarkdownGenerator()
        .generate_markdown(html, html2text_options=options, citations=False)
        .raw_markdown.strip()
    )


@pytest.mark.parametrize("option", ["images_as_html", "images_with_size"])
def test_raw_image_inside_link(option):
    options = {option: True}
    html = f'<a href="/guide">{IMAGE}</a>'
    assert render(html, **options) == f"[{RAW_IMAGE}](/guide)"


def test_raw_image_after_link_text():
    html = f'<a href="/guide">Read {IMAGE}</a>'
    assert render(html, images_as_html=True) == f"[Read {RAW_IMAGE}](/guide)"


def test_raw_image_outside_link():
    assert render(IMAGE, images_as_html=True) == RAW_IMAGE


def test_markdown_image_inside_link():
    html = f'<a href="/guide">{IMAGE}</a>'
    assert render(html) == "[![Guide](cover.png)](/guide)"


def test_raw_image_takes_precedence_over_automatic_alt_link():
    url = "https://example.org/guide"
    html = f'<a href="{url}"><img src="cover.png" alt="{url}"></a>'
    assert (
        render(html, images_to_alt=True, images_as_html=True)
        == f"[<img src='cover.png' alt='{url}' />]({url})"
    )
