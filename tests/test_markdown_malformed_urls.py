"""A malformed URL should not discard the rest of a page (#2792)."""

import asyncio

import pytest

from crawl4ai import AsyncWebCrawler, CacheMode, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.content_filter_strategy import PruningContentFilter
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator


@pytest.mark.parametrize(
    "template, target, inline_links",
    [
        ('<a href="{}">Calendar</a>', "//[broken", True),
        ('<a href="{}">Calendar</a>', "//[broken", False),
        ('<img src="{}" alt="Calendar">', "https://[::1/x.png", True),
        ('<a href="{}">Calendar</a>', "https://example.org\uff0fdocs", True),
    ],
)
def test_bad_url_preserves_page_and_neighboring_link(template, target, inline_links):
    element = template.format(target)
    html = f'<p>Before {element} after. See <a href="guide">Guide</a>.</p>'
    result = DefaultMarkdownGenerator().generate_markdown(
        html,
        base_url="https://example.org/docs/",
        html2text_options={"inline_links": inline_links},
    )

    assert "Before" in result.raw_markdown and "after" in result.raw_markdown
    assert "Calendar" in result.raw_markdown
    # Inline Markdown escapes opening brackets, reference definitions do not.
    expected = target.replace("[", r"\[") if inline_links else target
    assert expected in result.raw_markdown
    assert "https://example.org/docs/guide" in result.raw_markdown
    assert not result._generation_failed


def test_malformed_citation_does_not_discard_other_references():
    text, refs = DefaultMarkdownGenerator().convert_links_to_citations(
        "[Calendar](ftp://[broken/file) and [Guide](guide)", "https://example.org/"
    )

    assert "Calendar" in text
    assert "ftp://[broken/file" in refs
    assert "https://example.org/guide" in refs


def test_pruned_markdown_keeps_text_and_malformed_target():
    html = (
        "<body><article><p>Find all upcoming events in the "
        '<a href="//[broken">Calendar</a> and check the date before booking.'
        "</p></article></body>"
    )
    result = DefaultMarkdownGenerator(
        content_filter=PruningContentFilter(threshold=0.0)
    ).generate_markdown(html, base_url="https://example.org/")

    assert r"[Calendar](//\[broken)" in result.fit_markdown
    assert "before booking" in result.fit_markdown


@pytest.mark.parametrize("bad_base", [False, True])
def test_raw_crawl_retains_markdown_with_malformed_url(bad_base):
    base = '<base href="//[broken">' if bad_base else ""
    link = "calendar" if bad_base else "//[broken"
    html = (
        f"<html><head>{base}</head><body>"
        f'<p>Upcoming events in the <a href="{link}">Calendar</a>. '
        'Read the <a href="guide">Guide</a> for more information.</p>'
        "</body></html>"
    )

    async def run():
        strategy = AsyncHTTPCrawlerStrategy()
        async with AsyncWebCrawler(crawler_strategy=strategy) as crawler:
            config = CrawlerRunConfig(
                base_url="https://example.org/docs/", cache_mode=CacheMode.BYPASS
            )
            return await crawler.arun("raw:" + html, config=config)

    result = asyncio.run(run())
    assert result.success, result.error_message
    assert "Upcoming events" in result.markdown.raw_markdown
    assert "[Guide](https://example.org/docs/guide)" in result.markdown.raw_markdown
