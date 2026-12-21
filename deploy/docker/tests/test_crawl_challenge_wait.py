"""/crawl and /crawl/stream wait on self-solving challenges like /md does.

A request that does not set wait_for_challenge gets crawler.challenge_wait_sec;
one that sets it keeps its value, and 0 turns the wait off.

Handlers called directly, crawler stubbed: no browser or Redis needed.
"""

import asyncio
import copy

import pytest

from crawl4ai.models import CrawlResult


class RecordingCrawler:
    def __init__(self):
        self.configs = []

    async def arun(self, url, config=None, **kwargs):
        self.configs.append(config)
        return CrawlResult(url=url, html="", success=True)

    async def arun_many(self, urls, config=None, **kwargs):
        self.configs.extend(config if isinstance(config, list) else [config])
        return [CrawlResult(url=url, html="", success=True) for url in urls]


@pytest.fixture(params=["crawl", "stream"])
def waits(request, server_module, monkeypatch):
    """Run a request on one endpoint's handler, return the waits the crawler got."""
    import api
    import crawler_pool

    crawler = RecordingCrawler()

    async def get_crawler(*args, **kwargs):
        return crawler

    async def release_crawler(*args, **kwargs):
        return None

    # Offline: the seed check resolves DNS.
    monkeypatch.setattr(api, "validate_url_destination", lambda url: None)
    monkeypatch.setattr(crawler_pool, "get_crawler", get_crawler)
    monkeypatch.setattr(crawler_pool, "release_crawler", release_crawler)
    handler = {
        "crawl": api.handle_crawl_request,
        "stream": api.handle_stream_crawl_request,
    }[request.param]

    def call(server_wait=20, crawler_config=None, **kwargs):
        config = copy.deepcopy(server_module.config)
        config["crawler"].pop("challenge_wait_sec", None)
        if server_wait != "unset":
            config["crawler"]["challenge_wait_sec"] = server_wait
        crawler.configs.clear()
        asyncio.run(
            handler(
                urls=kwargs.pop("urls", ["https://example.com/"]),
                browser_config={},
                crawler_config=crawler_config or {},
                config=config,
                **kwargs,
            )
        )
        return [c.wait_for_challenge for c in crawler.configs]

    return call


def test_request_without_the_field_gets_the_server_wait(waits):
    assert waits(server_wait=20) == [20]


def test_several_urls_get_the_server_wait(waits):
    urls = ["https://example.com/", "https://example.org/"]
    assert waits(server_wait=20, urls=urls) == [20]


def test_missing_server_setting_defaults_to_15s(waits):
    assert waits(server_wait="unset") == [15]


def test_server_zero_disables(waits):
    assert waits(server_wait=0) == [None]


@pytest.mark.parametrize("sent", [0, 5])
def test_request_value_wins(waits, sent):
    assert waits(crawler_config={"wait_for_challenge": sent}) == [sent]


def test_each_entry_of_a_config_list(waits):
    entries = [
        {"url_matcher": "*example.com*", "wait_for_challenge": 5},
        {"url_matcher": "*example.org*", "wait_for_challenge": 0},
        {"url_matcher": "*"},
    ]
    crawler_configs = [{"type": "CrawlerRunConfig", "params": e} for e in entries]
    assert waits(server_wait=20, crawler_configs=crawler_configs) == [5, 0, 20]
