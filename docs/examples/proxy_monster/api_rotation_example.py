"""
proxy.monster API + Crawl4AI proxy rotation
-------------------------------------------

proxy.monster: rotating residential, ISP, datacenter and IPv6 proxies.
👉 https://proxy.monster/?utm_source=crawl4ai

    pip install crawl4ai proxy-monster
    export PROXY_MONSTER_API_KEY=pm_live_...   # Dashboard → Developers → API tokens (scope: read)
    export PM_SERVICE_ID=...                   # an active residential / IPv6 / rotating datacenter service

The API returns ready proxy URLs with targeting applied: here 5 sticky sessions in France,
each kept for 15 minutes, rotated round-robin across the crawl.
"""
import asyncio
import os

from proxy_monster import ProxyMonster

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig, ProxyConfig
from crawl4ai.proxy_strategy import RoundRobinProxyStrategy


async def main():
    pm = ProxyMonster()  # reads PROXY_MONSTER_API_KEY
    urls = pm.proxies(
        os.environ["PM_SERVICE_ID"],
        country="FR",
        session="sticky",
        session_minutes=15,
        quantity=5,
    )
    proxies = [ProxyConfig.from_string(u) for u in urls]
    print(f"{len(proxies)} sticky sessions in FR")

    run_config = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        proxy_rotation_strategy=RoundRobinProxyStrategy(proxies),
    )

    async with AsyncWebCrawler(config=BrowserConfig(headless=True)) as crawler:
        results = await crawler.arun_many(urls=["https://api.ipify.org?format=json"] * 10, config=run_config)
        for i, result in enumerate(results, 1):
            print(f"Request {i}: success={result.success} {result.cleaned_html[:80] if result.success else result.error_message}")


if __name__ == "__main__":
    asyncio.run(main())
