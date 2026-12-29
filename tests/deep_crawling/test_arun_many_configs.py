"""Per-seed config selection through arun_many, the deep-crawl decorator and BFS."""

from unittest.mock import Mock, patch

import pytest

from crawl4ai import (
    AsyncWebCrawler,
    BFSDeepCrawlStrategy,
    CrawlerRunConfig,
    CrawlResult,
    MemoryAdaptiveDispatcher,
    SemaphoreDispatcher,
)

A, B, C = (f"https://example.test/{name}" for name in "abc")


@pytest.fixture
def crawler(monkeypatch, tmp_path):
    # Each seed links to one child. Keep the real dispatcher and deep crawl.
    async def fetch(self, url, config, **kwargs):
        self.fetched.append((url, config.css_selector))
        return CrawlResult(
            url=url,
            html="",
            success=True,
            links={"internal": [{"href": f"{url}/child"}]},
            metadata={},
        )

    monkeypatch.setattr(
        "crawl4ai.async_dispatcher.get_true_memory_usage_percent", lambda: 0
    )
    monkeypatch.setattr(AsyncWebCrawler, "arun", fetch)
    crawler = AsyncWebCrawler(crawler_strategy=Mock(), base_directory=tmp_path)
    crawler.fetched = []
    return crawler


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    "dispatcher_cls", [MemoryAdaptiveDispatcher, SemaphoreDispatcher]
)
async def test_deep_configs_match_each_seed_and_skip_unmatched(
    crawler, stream, dispatcher_cls
):
    first = CrawlerRunConfig(
        url_matcher=A,
        css_selector="section",
        deep_crawl_strategy=BFSDeepCrawlStrategy(max_depth=0),
        stream=stream,
    )
    second_matcher = Mock(side_effect=lambda url: url in (A, B))
    second = CrawlerRunConfig(
        url_matcher=second_matcher,
        css_selector="article",
        deep_crawl_strategy=BFSDeepCrawlStrategy(max_depth=1),
        stream=not stream,
    )

    results = await crawler.arun_many(
        [A, B, C], config=[first, second], dispatcher=dispatcher_cls()
    )
    if stream:
        assert not crawler.fetched
        first_page = await anext(results)
        second_matcher.assert_not_called()
        results = [first_page] + [result async for result in results]

    assert crawler.fetched == [
        (A, "section"),
        (B, "article"),
        (f"{B}/child", "article"),
    ]
    assert [result.url for result in results] == [A, B, f"{B}/child", C]
    assert results[2].metadata["parent_url"] == B
    assert not results[3].success
    assert results[3].metadata["status"] == "no_config_match"
    assert C in results[3].error_message


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("deep_first", [False, True])
async def test_mixed_configs_dispatch_only_shallow_seeds(crawler, stream, deep_first):
    shallow = CrawlerRunConfig(url_matcher=A, css_selector="main", stream=stream)
    deep = CrawlerRunConfig(
        url_matcher=B,
        css_selector="article",
        deep_crawl_strategy=BFSDeepCrawlStrategy(max_depth=1),
        stream=stream,
    )
    configs = [deep, shallow] if deep_first else [shallow, deep]
    dispatcher = MemoryAdaptiveDispatcher()
    method = "run_urls_stream" if stream else "run_urls"
    with patch.object(
        dispatcher, method, wraps=getattr(dispatcher, method)
    ) as dispatch:
        results = await crawler.arun_many(
            [A, A, B], config=configs, dispatcher=dispatcher
        )
        if stream:
            results = [result async for result in results]

    assert [result.url for result in results] == [A, A, B, f"{B}/child"]
    assert crawler.fetched == [
        (A, "main"),
        (A, "main"),
        (B, "article"),
        (f"{B}/child", "article"),
    ]
    dispatch.assert_called_once()
    assert dispatch.call_args.kwargs["urls"] == [A, A]
    assert results[0].dispatch_result is not None
