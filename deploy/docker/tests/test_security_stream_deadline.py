"""/crawl/stream applies the wall-clock deadline to multi-URL crawls too.

Report 2026-12 (docker-virtual-scroll-unclamped): only the single-URL deep
crawl branch of handle_stream_crawl_request was wrapped in _with_deadline; the
arun_many branch had no deadline at all. Crawler stubbed: no browser.
"""
import asyncio

import pytest

import api


def test_multi_url_stream_stops_at_wall_clock(monkeypatch):
    async def slow_results():
        yield "first"
        await asyncio.sleep(30)
        yield "never"

    class _FakeCrawler:
        async def arun_many(self, urls, config, dispatcher):
            return slow_results()

    async def fake_get_crawler(cfg):
        return _FakeCrawler()

    monkeypatch.setattr("crawler_pool.get_crawler", fake_get_crawler)
    monkeypatch.setattr(api, "_normalize_and_validate_seeds", lambda urls: (urls, []))
    config = {
        "limits": {"wall_clock_s": 0.5},
        "crawler": {"memory_threshold_percent": 95.0,
                    "rate_limiter": {"base_delay": [1.0, 2.0]}},
    }

    async def run():
        _, gen, _ = await api.handle_stream_crawl_request(
            urls=["https://a.test/", "https://b.test/"],
            browser_config={}, crawler_config={}, config=config)
        seen = []
        try:
            async for r in gen:
                seen.append(r)
        except asyncio.TimeoutError:
            return seen, "deadline"
        return seen, "finished"

    async def bounded():
        try:
            return await asyncio.wait_for(run(), 5)
        except asyncio.TimeoutError:
            return None, "no deadline"  # our own guard fired, not the server's

    assert asyncio.run(bounded()) == (["first"], "deadline")
