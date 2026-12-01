from unittest.mock import AsyncMock, MagicMock

import pytest

from crawl4ai.async_configs import BrowserConfig
from crawl4ai.async_crawler_strategy import AsyncPlaywrightCrawlerStrategy


def _make_strategy(headless: bool = True, use_managed_browser: bool = False):
    strategy = AsyncPlaywrightCrawlerStrategy.__new__(AsyncPlaywrightCrawlerStrategy)
    strategy.browser_config = BrowserConfig(
        headless=headless,
        use_managed_browser=use_managed_browser,
    )
    return strategy


def _make_page(total_pages: int = 1, closed: bool = False):
    events = []

    page = MagicMock()
    page.is_closed.return_value = closed

    async def close():
        events.append("close")

    async def goto(url):
        events.append(f"goto:{url}")

    page.close = AsyncMock(side_effect=close)
    page.goto = AsyncMock(side_effect=goto)

    context = MagicMock()
    context.pages = [page] + [MagicMock() for _ in range(total_pages - 1)]

    async def new_page():
        events.append("new_page")
        return MagicMock()

    context.new_page = AsyncMock(side_effect=new_page)
    browser = MagicMock()
    browser.contexts = [context]
    context.browser = browser
    page.context = context

    return page, context, events


@pytest.mark.asyncio
async def test_last_page_in_headless_browser_replaced_then_closed():
    strategy = _make_strategy(headless=True, use_managed_browser=False)
    page, context, events = _make_page(total_pages=1)

    await strategy._close_crawl_page(page)

    assert events == ["new_page", "close"]
    context.new_page.assert_awaited_once()
    page.close.assert_awaited_once()
    page.goto.assert_not_awaited()


@pytest.mark.asyncio
async def test_last_page_in_managed_browser_replaced_then_closed():
    strategy = _make_strategy(headless=False, use_managed_browser=True)
    page, context, events = _make_page(total_pages=1)

    await strategy._close_crawl_page(page)

    assert events == ["new_page", "close"]
    context.new_page.assert_awaited_once()
    page.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_non_last_page_closed_directly_without_blank_replacement():
    strategy = _make_strategy(headless=True, use_managed_browser=False)
    page, context, events = _make_page(total_pages=2)

    await strategy._close_crawl_page(page)

    assert events == ["close"]
    context.new_page.assert_not_awaited()
    page.close.assert_awaited_once()


@pytest.mark.asyncio
async def test_already_closed_page_is_noop():
    strategy = _make_strategy(headless=True, use_managed_browser=False)
    page, context, events = _make_page(total_pages=1, closed=True)

    await strategy._close_crawl_page(page)

    assert events == []
    context.new_page.assert_not_awaited()
    page.close.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_page_failure_falls_back_to_about_blank():
    strategy = _make_strategy(headless=True, use_managed_browser=False)
    page, context, events = _make_page(total_pages=1)
    context.new_page = AsyncMock(side_effect=RuntimeError("context busy"))

    await strategy._close_crawl_page(page)

    assert events == ["goto:about:blank"]
    page.goto.assert_awaited_once_with("about:blank")
