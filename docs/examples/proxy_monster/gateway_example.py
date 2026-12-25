"""
proxy.monster residential gateway with Crawl4AI
-----------------------------------------------

proxy.monster: rotating residential, ISP, datacenter and IPv6 proxies.
👉 https://proxy.monster/?utm_source=crawl4ai

    pip install crawl4ai proxy-monster
    export PM_PROXY_USER=... PM_PROXY_PASS=...   # residential service access details

Country and session are encoded in the gateway password; `proxy_url` writes them for you.
"""
import asyncio
import os

from proxy_monster import new_session_id, proxy_url

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig, ProxyConfig

USER = os.environ["PM_PROXY_USER"]
PASS = os.environ["PM_PROXY_PASS"]


async def main():
    # Rotating: a new residential IP for every request, exiting in Germany.
    rotating = ProxyConfig.from_string(proxy_url(USER, PASS, country="DE"))

    # Sticky: the same US IP for 10 minutes (one session id = one IP).
    sticky = ProxyConfig.from_string(proxy_url(USER, PASS, country="US", lifetime=10, session=new_session_id()))

    async with AsyncWebCrawler(config=BrowserConfig(headless=True)) as crawler:
        for name, proxy in (("rotating DE", rotating), ("sticky US", sticky)):
            config = CrawlerRunConfig(proxy_config=proxy, cache_mode=CacheMode.BYPASS)
            for _ in range(2):
                result = await crawler.arun(url="https://api.ipify.org?format=json", config=config)
                print(f"[{name}] success={result.success} body={result.cleaned_html[:120] if result.success else result.error_message}")


if __name__ == "__main__":
    asyncio.run(main())
