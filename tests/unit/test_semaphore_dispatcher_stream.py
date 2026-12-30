"""SemaphoreDispatcher must support streaming like MemoryAdaptiveDispatcher.

AsyncWebCrawler.arun_many calls ``dispatcher.run_urls_stream(...)`` whenever
the run config has ``stream=True``, regardless of which dispatcher the user
passed, so a SemaphoreDispatcher used with a streaming config used to raise
AttributeError before crawling anything.
"""
import asyncio
from types import SimpleNamespace

import pytest

from crawl4ai.async_configs import CrawlerRunConfig
from crawl4ai.async_dispatcher import SemaphoreDispatcher


class FakeCrawler:
    async def arun(self, url, config=None, session_id=None):
        if url == "blocked":
            await asyncio.Event().wait()
        return SimpleNamespace(success=True, status_code=200, error_message="")


@pytest.mark.asyncio
async def test_semaphore_dispatcher_streams_results():
    dispatcher = SemaphoreDispatcher(semaphore_count=2)
    urls = ["https://example.com/a", "https://example.com/b"]

    # Same call shape AsyncWebCrawler.arun_many uses for stream=True.
    results = [
        result
        async for result in dispatcher.run_urls_stream(
            crawler=FakeCrawler(), urls=urls, config=CrawlerRunConfig(stream=True)
        )
    ]

    assert sorted(result.url for result in results) == urls
    assert all(result.result.success for result in results)


@pytest.mark.asyncio
async def test_semaphore_dispatcher_stream_close_cancels_pending():
    dispatcher = SemaphoreDispatcher(semaphore_count=2)
    stream = dispatcher.run_urls_stream(
        crawler=FakeCrawler(),
        urls=["https://example.com/fast", "blocked"],
        config=CrawlerRunConfig(stream=True),
    )

    first = await asyncio.wait_for(stream.__anext__(), timeout=5)
    assert first.url == "https://example.com/fast"

    # Closing the stream must not leave the blocked crawl running.
    await asyncio.wait_for(stream.aclose(), timeout=5)
