"""Crawl parameters passed to arun() without a config are not applied (issues #1230, #1656).

arun() reads them from CrawlerRunConfig only, so the crawl runs with the defaults. A warning names
the parameters that were not applied.
"""

from unittest.mock import MagicMock

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncCrawlerStrategy
from crawl4ai.async_logger import AsyncLoggerBase
from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.extraction_strategy import JsonCssExtractionStrategy
from crawl4ai.models import AsyncCrawlResponse

HTML = "<html><body><div class='item'><h2>one</h2></div><div class='item'><h2>two</h2></div></body></html>"
SCHEMA = {
    "name": "items",
    "baseSelector": "div.item",
    "fields": [{"name": "title", "selector": "h2", "type": "text"}],
}


class FakeBrowser(AsyncCrawlerStrategy):
    """Returns HTML without a browser and keeps the config each crawl received."""

    def __init__(self):
        self.configs = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    async def crawl(self, url, config=None, **kwargs):
        self.configs.append(config)
        return AsyncCrawlResponse(html=HTML, response_headers={}, status_code=200)


@pytest.fixture
def browser():
    return FakeBrowser()


@pytest.fixture
def logger():
    return MagicMock(spec=AsyncLoggerBase)


def warned_names(logger):
    """The parameters each arun() warning names, one list per warning."""
    return [
        call.kwargs["message"].split("Not applied: ")[1].rstrip(".").split(", ")
        for call in logger.warning.call_args_list
        if "arun() reads crawl parameters" in call.kwargs.get("message", "")
    ]


@pytest.mark.asyncio
async def test_warning_names_a_parameter_passed_without_config(browser, logger):
    async with AsyncWebCrawler(crawler_strategy=browser, logger=logger) as crawler:
        result = await crawler.arun(
            f"raw:{HTML}", extraction_strategy=JsonCssExtractionStrategy(SCHEMA)
        )

    assert warned_names(logger) == [["extraction_strategy"]]
    # The warning is the only change: the crawl still runs with the default config
    assert result.success
    assert result.extracted_content is None


@pytest.mark.asyncio
async def test_warning_names_every_parameter_and_the_crawl_uses_the_defaults(
    browser, logger
):
    async with AsyncWebCrawler(crawler_strategy=browser, logger=logger) as crawler:
        result = await crawler.arun(
            f"raw:{HTML}",
            session_id="s1",
            screenshot=True,
            pdf=False,
            bypass_cache=True,
            proxy_config={"server": "http://127.0.0.1:9"},
        )

    assert warned_names(logger) == [
        ["bypass_cache", "pdf", "proxy_config", "screenshot", "session_id"]
    ]
    assert result.success
    assert browser.configs[0].session_id is None
    assert browser.configs[0].screenshot is False
    assert browser.configs[0].proxy_config is None


@pytest.mark.asyncio
async def test_warning_is_shown_when_the_crawler_is_not_verbose(browser, capsys):
    config = BrowserConfig(verbose=False)
    async with AsyncWebCrawler(crawler_strategy=browser, config=config) as crawler:
        await crawler.arun(f"raw:{HTML}", session_id="s1")

    out, err = capsys.readouterr()
    assert "Not applied: session_id" in " ".join((out + err).split())


@pytest.mark.asyncio
async def test_no_warning_from_arun_many(browser, logger):
    """The dispatcher passes session_id next to the config for every URL."""
    async with AsyncWebCrawler(crawler_strategy=browser, logger=logger) as crawler:
        results = await crawler.arun_many(
            [f"raw:{HTML}", f"raw:{HTML}"],
            config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS),
        )

    assert [r.success for r in results] == [True, True]
    assert warned_names(logger) == []


@pytest.mark.asyncio
async def test_no_warning_without_parameters(browser, logger):
    async with AsyncWebCrawler(crawler_strategy=browser, logger=logger) as crawler:
        await crawler.arun(f"raw:{HTML}")

    assert warned_names(logger) == []


@pytest.mark.asyncio
async def test_no_warning_for_a_name_the_scraping_strategy_receives(
    browser, logger, monkeypatch
):
    """Names that CrawlerRunConfig does not have still reach the scraping strategy."""
    received = {}
    scrap = LXMLWebScrapingStrategy.scrap

    def spy(self, url, html, **kwargs):
        received.update(kwargs)
        return scrap(self, url, html, **kwargs)

    monkeypatch.setattr(LXMLWebScrapingStrategy, "scrap", spy)
    async with AsyncWebCrawler(crawler_strategy=browser, logger=logger) as crawler:
        await crawler.arun(f"raw:{HTML}", my_option="x")

    assert received["my_option"] == "x"
    assert warned_names(logger) == []
