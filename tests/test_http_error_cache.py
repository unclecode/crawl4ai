from unittest.mock import AsyncMock

import pytest

from crawl4ai import AsyncWebCrawler, CacheMode, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.async_database import async_db_manager
from crawl4ai.models import AsyncCrawlResponse


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [500, 404])
async def test_http_error_caching(monkeypatch, status):
    strategy = AsyncHTTPCrawlerStrategy()
    response = AsyncCrawlResponse(
        html="<html><body><p>" + "Error page text " * 60 + "</p></body></html>",
        response_headers={},
        status_code=status,
    )
    monkeypatch.setattr(strategy, "crawl", AsyncMock(return_value=response))
    monkeypatch.setattr(
        async_db_manager, "aget_cached_url", AsyncMock(return_value=None)
    )
    write = AsyncMock()
    monkeypatch.setattr(async_db_manager, "acache_url", write)

    async with AsyncWebCrawler(crawler_strategy=strategy, verbose=False) as crawler:
        result = await crawler.arun(
            "https://example.invalid/page",
            config=CrawlerRunConfig(cache_mode=CacheMode.ENABLED),
        )

    assert result.success
    assert result.status_code == status
    if status == 500:
        write.assert_not_awaited()
    else:
        write.assert_awaited_once()
