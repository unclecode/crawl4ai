"""JavaScript wait_for conditions on a local, blank Chromium page."""

import asyncio

import pytest
import pytest_asyncio
from playwright.async_api import async_playwright

from crawl4ai.async_crawler_strategy import AsyncPlaywrightCrawlerStrategy


@pytest_asyncio.fixture
async def page():
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        try:
            yield await browser.new_page()
        finally:
            await browser.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "condition",
    [
        "js:() => new Promise(resolve => setTimeout(() => resolve(true), 500))",
        "js:() => new Promise(() => {})",
    ],
)
async def test_pending_condition_respects_timeout(page, condition):
    strategy = AsyncPlaywrightCrawlerStrategy()

    # Guard the test itself in case the page keeps waiting indefinitely.
    result = await asyncio.wait_for(strategy.smart_wait(page, condition, timeout=25), 3)
    assert result is False
    assert await strategy.smart_wait(page, "js:async () => true", timeout=1000) is True


@pytest.mark.asyncio
async def test_polling_stops_before_the_next_check_if_time_runs_out(page):
    strategy = AsyncPlaywrightCrawlerStrategy()
    await page.evaluate("window.timer = 0")
    condition = "() => ++timer === 2"

    assert await strategy.smart_wait(page, condition, timeout=20) is False
    assert await page.evaluate("window.timer") == 1
    await page.evaluate("window.timer = 0")
    assert await strategy.smart_wait(page, condition, timeout=1000) is True
