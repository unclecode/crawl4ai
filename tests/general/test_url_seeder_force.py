import asyncio

import httpx

from crawl4ai.async_configs import SeedingConfig
from crawl4ai.async_url_seeder import AsyncUrlSeeder

PAGE = "https://example.test/article"
SITEMAP = f"<urlset><url><loc>{PAGE}</loc></url></urlset>"
HEAD = "<html><head><title>{}</title></head><body></body></html>"


def config(*, force=False):
    return SeedingConfig(
        source="sitemap", extract_head=True, concurrency=1, force=force
    )


class Site:
    def __init__(self):
        self.title = "Original title"
        self.article_requests = 0
        self.hold_sitemap = False
        self.sitemap_requested = asyncio.Event()
        self.sitemap_resume = asyncio.Event()

    async def handle(self, request):
        if request.url.path == "/sitemap.xml":
            if request.method == "HEAD" and self.hold_sitemap:
                self.hold_sitemap = False
                self.sitemap_requested.set()
                await self.sitemap_resume.wait()
            return httpx.Response(200, text=SITEMAP)
        if request.url.path == "/article":
            self.article_requests += 1
            return httpx.Response(200, text=HEAD.format(self.title))
        return httpx.Response(404)

    def client(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))


def title(rows):
    (row,) = rows
    assert row["status"] == "valid"
    return row["head_data"]["title"]


def test_forced_head_extraction_refetches_and_refreshes_cache(tmp_path):
    async def run():
        site = Site()
        async with site.client() as client:
            seeder = AsyncUrlSeeder(
                client=client, base_directory=tmp_path, cache_root=tmp_path / "cache"
            )
            initial = await seeder.extract_head_for_urls([PAGE], config())
            assert title(initial) == site.title
            site.title = "Updated title"
            cached = await seeder.extract_head_for_urls([PAGE], config())
            assert title(cached) == "Original title"
            refreshed = await seeder.extract_head_for_urls([PAGE], config(force=True))
            assert title(refreshed) == site.title
            cached = await seeder.extract_head_for_urls([PAGE], config())
            assert title(cached) == site.title
            assert site.article_requests == 2

    asyncio.run(run())


def test_force_discovery_does_not_change_later_head_extraction(tmp_path):
    async def run():
        site = Site()
        async with site.client() as client:
            seeder = AsyncUrlSeeder(
                client=client, base_directory=tmp_path, cache_root=tmp_path / "cache"
            )
            assert title(await seeder.urls("example.test", config())) == site.title
            site.title = "Refreshed through discovery"
            assert (
                title(await seeder.urls("example.test", config(force=True)))
                == site.title
            )
            site.title = "Should still use the refreshed cache"
            cached = await seeder.extract_head_for_urls([PAGE])
            assert title(cached) == "Refreshed through discovery"
            assert site.article_requests == 2

    asyncio.run(run())


def test_discovery_calls_keep_their_own_cache_policy(tmp_path):
    async def run():
        site = Site()
        async with site.client() as client:
            seeder = AsyncUrlSeeder(
                client=client, base_directory=tmp_path, cache_root=tmp_path / "cache"
            )
            assert title(await seeder.urls("example.test", config())) == site.title
            site.title = "Updated title"
            site.hold_sitemap = True
            refresh = asyncio.create_task(
                seeder.urls("example.test", config(force=True))
            )
            try:
                await asyncio.wait_for(site.sitemap_requested.wait(), timeout=5)
                cached = await seeder.urls("example.test", config())
                assert title(cached) == "Original title"
            finally:
                site.sitemap_resume.set()
                refreshed = await asyncio.wait_for(refresh, timeout=5)
            assert title(refreshed) == site.title
            assert site.article_requests == 2

    asyncio.run(run())
