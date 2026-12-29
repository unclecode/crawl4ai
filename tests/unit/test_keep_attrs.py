"""CrawlerRunConfig(keep_attrs=[...]) keeps those attributes in cleaned_html."""

import asyncio

import pytest

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.config import IMPORTANT_ATTRS
from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy

HTML = (
    '<html><body><article class="post" onclick="track()">'
    '<time datetime="2026-12-01" d="1">1 December</time>'
    '<button aria-label="Close" data-id="7">X</button>'
    "</article></body></html>"
)


def _cleaned_html(**config):
    async def run():
        async with AsyncWebCrawler(
            crawler_strategy=AsyncHTTPCrawlerStrategy()
        ) as crawler:
            result = await crawler.arun(
                f"raw:{HTML}", config=CrawlerRunConfig(verbose=False, **config)
            )
            assert result.success, result.error_message
            return result.cleaned_html

    return asyncio.run(run())


@pytest.mark.parametrize("collection", [list, tuple, set])
def test_keep_attrs_adds_to_the_default_attributes(collection):
    # lxml lowercases attribute names, so "dateTime" has to match "datetime"
    names = collection(["dateTime", "aria-label", "data-id"])
    cleaned = _cleaned_html(keep_attrs=names)

    assert '<time datetime="2026-12-01">' in cleaned
    assert '<button aria-label="Close" data-id="7">' in cleaned
    assert '<article class="post">' in cleaned  # class stays, onclick goes


def test_other_attributes_are_removed_without_keep_attrs():
    cleaned = _cleaned_html()

    assert '<article class="post">' in cleaned
    assert "<time>" in cleaned
    assert "<button>" in cleaned


def test_keep_attrs_works_together_with_keep_data_attributes():
    cleaned = _cleaned_html(keep_attrs=["datetime"], keep_data_attributes=True)

    assert '<time datetime="2026-12-01">' in cleaned
    assert '<button data-id="7">' in cleaned


@pytest.mark.parametrize(
    "value", [None, True, "datetime", [["datetime"]], [{"datetime": True}]]
)
def test_values_that_are_not_names_in_a_list_are_ignored(value):
    assert _cleaned_html(keep_attrs=value) == _cleaned_html()


def test_a_subclass_keeps_its_own_default_attributes():
    class Scraper(LXMLWebScrapingStrategy):
        def remove_unwanted_attributes_fast(self, root, important_attrs=None, **kwargs):
            if important_attrs is None:
                important_attrs = {*IMPORTANT_ATTRS, "datetime"}
            return super().remove_unwanted_attributes_fast(
                root, important_attrs, **kwargs
            )

    # "class" is a default attribute, so it adds nothing
    cleaned = _cleaned_html(scraping_strategy=Scraper(), keep_attrs=["class"])

    assert '<time datetime="2026-12-01">' in cleaned
