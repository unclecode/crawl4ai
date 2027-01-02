"""
Tests for documents that start with an XML declaration.

XHTML pages and feeds often open with ``<?xml version="1.0" encoding="UTF-8"?>``.
lxml raises ValueError for a str with such a declaration, so the scraper returned
its "Crawl4AI Error" text instead of the page, prefetch mode found no links and
the lxml based strategies extracted nothing.
"""

import pytest

from crawl4ai import (
    AsyncWebCrawler,
    CacheMode,
    CrawlerRunConfig,
    JsonLxmlExtractionStrategy,
    JsonXPathExtractionStrategy,
)
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.content_filter_strategy_lxml import PruningContentFilterLXML
from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.utils import (
    extract_metadata_using_lxml,
    preprocess_html_for_schema,
    quick_extract_links,
    strip_xml_declaration,
)

URL = "https://example.com/guide/"
PAGE = """<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Strict//EN"
  "http://www.w3.org/TR/xhtml1/DTD/xhtml1-strict.dtd">
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
<head><title>Café guide</title></head>
<body>
<h1>Café guide</h1>
<div class="item"><p>The first café on the list opens at seven in the morning
and serves breakfast until noon every day of the week.</p>
<a href="/first">First café</a></div>
</body>
</html>"""

DECLARATIONS = [
    '<?xml version="1.0" encoding="UTF-8"?>\n',
    "<?xml version='1.0' encoding='iso-8859-1' standalone='yes' ?>",
    '<?xml version="1.0" encoding="utf-8">\n',
    '<?xml version="1.0"?>\n',
]
with_declaration = pytest.mark.parametrize("declaration", DECLARATIONS)


@with_declaration
def test_scraper_gives_the_same_result_as_without_declaration(declaration):
    strategy = LXMLWebScrapingStrategy()

    result = strategy.scrap(URL, declaration + PAGE)

    assert result.success
    assert result == strategy.scrap(URL, PAGE)
    assert "The first café on the list" in result.cleaned_html
    assert [link.href for link in result.links.internal] == [
        "https://example.com/first"
    ]


@with_declaration
@pytest.mark.parametrize(
    "parse",
    [
        lambda html: quick_extract_links(html, URL),
        lambda html: preprocess_html_for_schema(html),
        lambda html: extract_metadata_using_lxml(html),
        lambda html: PruningContentFilterLXML().filter_content(html),
    ],
    ids=["prefetch_links", "fit_html", "metadata", "pruning_lxml"],
)
def test_helpers_give_the_same_result_as_without_declaration(parse, declaration):
    assert "caf" in str(parse(PAGE)).lower()
    assert parse(declaration + PAGE) == parse(PAGE)


@with_declaration
@pytest.mark.parametrize(
    "strategy_class, base, link",
    [
        (JsonXPathExtractionStrategy, "//div[@class='item']", ".//a"),
        (JsonLxmlExtractionStrategy, "div.item", "a"),
    ],
)
def test_lxml_extraction_strategies(strategy_class, base, link, declaration):
    strategy = strategy_class(
        {
            "baseSelector": base,
            "fields": [{"name": "name", "selector": link, "type": "text"}],
        }
    )

    assert strategy.extract(URL, declaration + PAGE) == [{"name": "First café"}]


@pytest.mark.parametrize(
    "html",
    [
        "",
        "<p>no declaration</p>",
        "<pre>&lt;?xml version='1.0' encoding='utf-8'?&gt;</pre>",
        "<p>later</p><?xml version='1.0' encoding='utf-8'?>",
        "<?xml-stylesheet href='a.xsl'?><p>text</p>",
    ],
)
def test_other_documents_are_left_alone(html):
    assert strip_xml_declaration(html) == html


def test_bytes_are_still_accepted():
    strategy = JsonXPathExtractionStrategy(
        {"baseSelector": "//p", "fields": [{"name": "text", "type": "text"}]}
    )

    html = b'<?xml version="1.0" encoding="utf-8"?><p>text</p>'

    assert strategy.extract(URL, html) == [{"text": "text"}]


@pytest.mark.asyncio
async def test_crawl_keeps_the_page_and_its_raw_html():
    html = DECLARATIONS[0] + PAGE

    async with AsyncWebCrawler(crawler_strategy=AsyncHTTPCrawlerStrategy()) as crawler:
        result = await crawler.arun(
            f"raw:{html}",
            config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS, base_url=URL),
        )

    assert result.success
    assert result.html == html
    assert "Crawl4AI Error" not in result.markdown.raw_markdown
    assert "# Café guide" in result.markdown.raw_markdown
    assert "[First café](https://example.com/first)" in result.markdown.raw_markdown
