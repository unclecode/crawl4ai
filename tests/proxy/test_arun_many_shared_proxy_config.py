"""
arun_many() passes one CrawlerRunConfig to every URL, and arun() used to write the
proxy of the current attempt to it. While one crawl was fetching, the others read
that single proxy instead of the proxy list, so a blocked page was not retried
through the remaining proxies, and rotated crawls left through another crawl's proxy.
No network needed: the crawler strategy is a fake.
"""

import asyncio
from collections import Counter

import pytest

from crawl4ai import AsyncWebCrawler, CacheMode, CrawlerRunConfig, ProxyConfig
from crawl4ai.async_crawler_strategy import AsyncCrawlerStrategy
from crawl4ai.models import AsyncCrawlResponse
from crawl4ai.proxy_strategy import RoundRobinProxyStrategy

DATACENTER = "http://datacenter.example:8080"
RESIDENTIAL = "http://residential.example:9090"
URLS = [f"https://shop.example/item/{i}" for i in range(6)]
PAGE = (
    "<html><head><title>Item</title></head><body><main>"
    + "<p>A real product page with a description, a price and some reviews.</p>" * 20
    + "</main></body></html>"
)


class FakeSite(AsyncCrawlerStrategy):
    """Answers 403 unless the request leaves through a proxy in `allowed`."""

    def __init__(self, allowed):
        self.allowed = allowed
        self.requests = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def crawl(self, url, config=None, **kwargs):
        # Like the real strategies, read the proxy only after waiting for something
        await asyncio.sleep(0.02)
        proxy = config.proxy_config.server if config.proxy_config else None
        self.requests.setdefault(url, []).append(proxy)
        if proxy in self.allowed:
            return AsyncCrawlResponse(html=PAGE, response_headers={}, status_code=200)
        return AsyncCrawlResponse(
            html="<html><body>Access Denied</body></html>",
            response_headers={},
            status_code=403,
        )


def _config(**kwargs):
    return CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        verbose=False,
        mean_delay=0,
        max_range=0,
        **kwargs,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_every_url_escalates_through_the_proxy_list(stream):
    proxies = [
        ProxyConfig.DIRECT,
        ProxyConfig(server=DATACENTER),
        ProxyConfig(server=RESIDENTIAL),
    ]
    config = _config(proxy_config=proxies, stream=stream)
    before = list(config.proxy_config)
    site = FakeSite(allowed={RESIDENTIAL})

    async with AsyncWebCrawler(crawler_strategy=site) as crawler:
        results = await crawler.arun_many(URLS, config=config)
        if stream:
            results = [result async for result in results]

    assert {r.url: r.success for r in results} == {url: True for url in URLS}
    assert site.requests == {url: [None, DATACENTER, RESIDENTIAL] for url in URLS}
    assert [r.crawl_stats["attempts"] for r in results] == [3] * len(URLS)
    # The caller's config is still usable for the next crawl
    assert config.proxy_config == before


@pytest.mark.asyncio
async def test_each_crawl_leaves_through_the_proxy_it_was_given():
    pool = [f"http://proxy{i}.example:8080" for i in range(3)]
    config = _config(
        proxy_rotation_strategy=RoundRobinProxyStrategy(
            [ProxyConfig(server=server) for server in pool]
        ),
    )
    site = FakeSite(allowed=set(pool))

    async with AsyncWebCrawler(crawler_strategy=site) as crawler:
        results = await crawler.arun_many(URLS, config=config)

    used = Counter(proxy for proxies in site.requests.values() for proxy in proxies)
    assert used == {server: 2 for server in pool}
    for result in results:
        reported = [p["proxy"] for p in result.crawl_stats["proxies_used"]]
        assert site.requests[result.url] == reported


@pytest.mark.asyncio
async def test_rotation_is_even_when_robots_txt_is_checked():
    pool = [f"http://proxy{i}.example:8080" for i in range(3)]
    config = _config(
        proxy_rotation_strategy=RoundRobinProxyStrategy(
            [ProxyConfig(server=server) for server in pool]
        ),
        check_robots_txt=True,
    )
    site = FakeSite(allowed=set(pool))

    async def can_fetch(url, user_agent="*"):
        await asyncio.sleep(0.02)
        return True

    async with AsyncWebCrawler(crawler_strategy=site) as crawler:
        crawler.robots_parser.can_fetch = can_fetch
        results = await crawler.arun_many(URLS, config=config)

    assert all(r.success for r in results)
    used = Counter(proxy for proxies in site.requests.values() for proxy in proxies)
    assert used == {server: 2 for server in pool}


@pytest.mark.asyncio
async def test_rotated_proxy_is_still_readable_from_the_config():
    """docs/examples/proxy_rotation_demo.py reads it after each arun()."""
    pool = [f"http://proxy{i}.example:8080" for i in range(2)]
    config = _config(
        proxy_rotation_strategy=RoundRobinProxyStrategy(
            [ProxyConfig(server=server) for server in pool]
        )
    )
    seen = []
    async with AsyncWebCrawler(crawler_strategy=FakeSite(set(pool))) as crawler:
        for url in URLS[:2]:
            await crawler.arun(url, config=config)
            seen.append(config.proxy_config.server)

    assert seen == pool
