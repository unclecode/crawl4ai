"""A page that got a rate-limit status is requested again, up to max_retries times."""

import asyncio

import pytest

from crawl4ai import (
    AsyncWebCrawler,
    CrawlerRunConfig,
    MemoryAdaptiveDispatcher,
    RateLimiter,
    SemaphoreDispatcher,
)
from crawl4ai.models import CrawlResult

URL = "http://site.test/page"


def crawl(make_dispatcher, statuses, stream=False, urls=(URL,), **limiter_args):
    """Run arun_many() against scripted statuses; the last one repeats."""
    requests = []

    async def arun(url, config=None, session_id=None):
        status = statuses[min(requests.count(url), len(statuses) - 1)]
        requests.append(url)
        return CrawlResult(
            url=url,
            html="x",
            success=status == 200,
            status_code=status,
            error_message="" if status == 200 else f"HTTP {status}",
        )

    async def run():
        crawler = AsyncWebCrawler()
        crawler.arun = arun
        limiter = RateLimiter(base_delay=(0, 0.001), max_delay=0.01, **limiter_args)
        results = await crawler.arun_many(
            list(urls),
            config=CrawlerRunConfig(stream=stream),
            dispatcher=make_dispatcher(limiter),
        )
        return [r async for r in results] if stream else results

    return asyncio.run(run()), requests


def memory(limiter):
    return MemoryAdaptiveDispatcher(
        memory_threshold_percent=101,
        critical_threshold_percent=101,
        rate_limiter=limiter,
    )


def semaphore(limiter):
    return SemaphoreDispatcher(rate_limiter=limiter)


MODES = [(memory, False), (memory, True), (semaphore, False)]


@pytest.mark.parametrize("make_dispatcher, stream", MODES)
@pytest.mark.parametrize("status", [429, 503])
def test_page_is_retried_until_it_loads(make_dispatcher, stream, status):
    results, requests = crawl(make_dispatcher, [status, status, 200], stream)
    assert len(requests) == 3
    assert [(r.success, r.status_code) for r in results] == [(True, 200)]
    assert not results[0].dispatch_result.error_message


@pytest.mark.parametrize("make_dispatcher, stream", MODES)
@pytest.mark.parametrize("max_retries", [0, 2])
def test_stops_after_max_retries(make_dispatcher, stream, max_retries):
    results, requests = crawl(make_dispatcher, [429], stream, max_retries=max_retries)
    assert len(requests) == 1 + max_retries
    assert [(r.success, r.status_code) for r in results] == [(False, 429)]


@pytest.mark.parametrize("make_dispatcher, stream", MODES)
def test_other_errors_are_not_retried(make_dispatcher, stream):
    results, requests = crawl(make_dispatcher, [404], stream)
    assert len(requests) == 1
    assert results[0].status_code == 404


@pytest.mark.parametrize("make_dispatcher, stream", MODES)
def test_each_url_has_its_own_retries(make_dispatcher, stream):
    urls = [f"{URL}/{i}" for i in range(6)]
    results, requests = crawl(make_dispatcher, [429, 200], stream, urls, max_retries=1)
    assert sorted(requests) == sorted(urls * 2)
    assert all(r.success for r in results)
