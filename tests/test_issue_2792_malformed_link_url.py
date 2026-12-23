"""One malformed link URL must not replace the whole Markdown with an error.

Fixes #2792 (found by our run on the Firecrawl scrape-content dataset).
Bug: html2text calls urllib.parse.urljoin on every link, image and <base> URL. urljoin raises
ValueError for a URL like "//[www.example.edu/calendar" (an unclosed IPv6 bracket), and
DefaultMarkdownGenerator.generate_markdown then returns "Error converting HTML to markdown: ..."
instead of the page. A malformed <base href> in the raw HTML fails the whole crawl.
Expected: the page is converted; the bad URL is kept as written (a bad <base href> is ignored).
"""

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
from crawl4ai.content_filter_strategy import PruningContentFilter
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

PAGE_URL = "https://www.example.edu/history/faculty/dr-jane-doe.html"
# The shape seen on a real page: a Markdown link pasted into an href.
BAD = "//[www.example.edu/calendar/#/academic](https://www.example.edu/calendar/#/academic)"
# Part of BAD that must still be in the Markdown: the malformed URL is kept as written.
BAD_PART = "www.example.edu/calendar"
SENTENCE = (
    "Dr. Jane Doe teaches the history of the American South and of the Civil War era."
)
TEXT = "<p>" + " ".join([SENTENCE] * 4) + "</p>"


def page(extra, head=""):
    return f"<html><head>{head}</head><body><h1>Dr. Jane Doe</h1>{TEXT}{extra}</body></html>"


def md(html, **options):
    gen = DefaultMarkdownGenerator(options=options or None)
    return gen.generate_markdown(html, base_url=PAGE_URL)


def test_malformed_link_keeps_the_page():
    r = md(page(f'<a href="{BAD}">Academic Calendar</a>'))
    assert SENTENCE in r.raw_markdown
    assert BAD_PART in r.raw_markdown


def test_malformed_link_keeps_its_text():
    r = md(page(f'<a href="{BAD}">Academic Calendar</a>'))
    assert "Academic Calendar" in r.raw_markdown


def test_malformed_link_keeps_the_citations():
    r = md(page(f'<a href="{BAD}">Academic Calendar</a><a href="/about">About</a>'))
    assert "https://www.example.edu/about" in r.references_markdown


def test_malformed_image_src_keeps_the_page():
    r = md(page(f'<img src="{BAD}" alt="campus">'))
    assert SENTENCE in r.raw_markdown
    assert BAD_PART in r.raw_markdown


def test_malformed_reference_style_link_keeps_the_page():
    # inline_links=False writes the URLs as a reference list (another urljoin call)
    r = md(page(f'<a href="{BAD}">Academic Calendar</a>'), inline_links=False)
    assert SENTENCE in r.raw_markdown
    assert BAD_PART in r.raw_markdown


def test_malformed_netloc_keeps_the_page():
    # urljoin also raises when the host changes under NFKC normalization (all Python versions)
    r = md(page('<a href="//ex\u2100ample.com/x">odd host</a>'))
    assert SENTENCE in r.raw_markdown


def test_bracketed_non_ip_host_keeps_the_page():
    # recent urljoin (3.11.4+, and 3.10 security releases) also raises for "[host]" that is not an IP
    r = md(page('<a href="http://[notanip]/x">odd host</a>'))
    assert SENTENCE in r.raw_markdown


def test_malformed_base_href_is_ignored():
    r = md(page('<a href="rel.html">Relative</a>', head=f'<base href="{BAD}">'))
    assert "(https://www.example.edu/history/faculty/rel.html)" in r.raw_markdown


def test_malformed_link_keeps_fit_markdown():
    gen = DefaultMarkdownGenerator(content_filter=PruningContentFilter())
    r = gen.generate_markdown(
        page(f'<a href="{BAD}">Academic Calendar</a>'), base_url=PAGE_URL
    )
    assert SENTENCE in r.fit_markdown


def test_citations_keep_a_malformed_url():
    # convert_links_to_citations joins non-http URLs with the base (fast_urljoin -> urljoin)
    gen = DefaultMarkdownGenerator()
    text, refs = gen.convert_links_to_citations(
        "see [files](ftp://[files.example.edu/x) here", PAGE_URL
    )
    assert "ftp://[files.example.edu/x" in refs


def test_valid_links_still_resolve():
    # control: must pass before and after the fix
    r = md(page('<a href="/about">About</a> <a href="staff.html">Staff</a>'))
    assert "(https://www.example.edu/about)" in r.raw_markdown
    assert "(https://www.example.edu/history/faculty/staff.html)" in r.raw_markdown


@pytest.mark.asyncio
async def test_crawl_with_malformed_link_returns_the_page():
    html = page(f'<a href="{BAD}">Academic Calendar</a>')
    async with AsyncWebCrawler(config=BrowserConfig(verbose=False)) as crawler:
        r = await crawler.arun(
            "raw:" + html, config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS)
        )
    assert SENTENCE in r.markdown.raw_markdown


@pytest.mark.asyncio
async def test_crawl_with_malformed_base_href_succeeds():
    html = page('<a href="rel.html">Relative</a>', head=f'<base href="{BAD}">')
    async with AsyncWebCrawler(config=BrowserConfig(verbose=False)) as crawler:
        r = await crawler.arun(
            "raw:" + html, config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS)
        )
    assert r.success, r.error_message
