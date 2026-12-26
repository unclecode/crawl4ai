"""A relative <base href> must be resolved against the page URL in markdown links (#2550).

Before the fix, ``<base href="/sub/">`` gave markdown links like ``/sub/page.html``,
with no scheme or host.
"""

import asyncio

import pytest

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

PAGE_URL = "https://example.com/app/index.html"


def _page(head, tail=""):
    return (
        f"<html><head>{head}</head>"
        "<body><p>Read the <a href='page.html'>page</a> for more text here.</p>"
        f"{tail}</body></html>"
    )


CASES = [
    ("<base href='/sub/'>", "https://example.com/sub/page.html"),
    ("<base href='sub/'>", "https://example.com/app/sub/page.html"),
    (
        "<base href='https://cdn.example.com/docs/'>",
        "https://cdn.example.com/docs/page.html",
    ),
    ("<base href='//[broken'>", "https://example.com/app/page.html"),
    ("<base href=//[broken >", "https://example.com/app/page.html"),
    ("", "https://example.com/app/page.html"),
    ("<base href=sub/ >", "https://example.com/app/sub/page.html"),
    ("<base href='sub/' data-href='alt/'>", "https://example.com/app/sub/page.html"),
    ("<base data-href='alt/'>", "https://example.com/app/page.html"),
    (
        "<!-- <base href='ignored/'> --><base href='sub/'>",
        "https://example.com/app/sub/page.html",
    ),
]


@pytest.mark.parametrize("head, expected", CASES)
@pytest.mark.parametrize("content_source", ["cleaned_html", "raw_html"])
def test_markdown_links_use_resolved_base(head, expected, content_source):
    _assert_markdown_links(_page(head), expected, content_source)


@pytest.mark.parametrize(
    "html, expected",
    [
        (
            _page("", "<template><base href=preview/ ></template>"),
            "https://example.com/app/page.html",
        ),
        (
            _page("<template><base href='preview/'></template>"),
            "https://example.com/app/page.html",
        ),
        (
            _page(
                "<template><template><base href=preview/ ></template></template>"
                "<base href='live/'>"
            ),
            "https://example.com/app/live/page.html",
        ),
    ],
)
def test_cleaned_markdown_ignores_template_base(html, expected):
    _assert_markdown_links(html, expected, "cleaned_html")


def _assert_markdown_links(html, expected, content_source):
    async def run():
        crawler = AsyncWebCrawler()
        config = CrawlerRunConfig(
            markdown_generator=DefaultMarkdownGenerator(content_source=content_source)
        )
        return await crawler.aprocess_html(
            url=PAGE_URL,
            html=html,
            extracted_content=None,
            config=config,
            screenshot_data=None,
            pdf_data=None,
            verbose=False,
        )

    result = asyncio.run(run())
    assert f"[page]({expected})" in result.markdown.raw_markdown
    assert f"⟨1⟩ {expected}:" in result.markdown.references_markdown
