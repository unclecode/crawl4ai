"""The Common Crawl cache must only ever hold a complete listing.

The index response was written to the cache file while it was streamed. A run
that stopped early (max_urls) or lost its connection left a truncated file, and
every later run for that domain was served from it.

No network: the Common Crawl index is an httpx.MockTransport.
"""

import json

import httpx
import pytest

from crawl4ai import AsyncUrlSeeder, SeedingConfig

URLS = [f"https://example.com/docs/{i}" for i in range(500)]


class CommonCrawlIndex:
    def __init__(self, drop_first_after=None):
        self.queries = 0
        self.drop_first_after = drop_first_after

    def __call__(self, request):
        self.queries += 1
        drop_after = self.drop_first_after if self.queries == 1 else None

        async def body():
            for i, url in enumerate(URLS):
                if i == drop_after:
                    raise httpx.ReadError("connection dropped", request=request)
                yield (json.dumps({"url": url}) + "\n").encode()

        return httpx.Response(200, content=body())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("first_run", "drop_first_after"),
    [({"max_urls": 5}, None), ({}, 200)],
    ids=["stopped at max_urls", "connection dropped"],
)
async def test_partial_common_crawl_listing_is_not_cached(
    tmp_path, first_run, drop_first_after
):
    index = CommonCrawlIndex(drop_first_after)
    async with httpx.AsyncClient(transport=httpx.MockTransport(index)) as client:
        seeder = AsyncUrlSeeder(
            client=client, base_directory=tmp_path, cache_root=tmp_path / "heads"
        )
        seeder.index_id = "CC-MAIN-2026-50"  # else it is looked up online

        async def seed(**options):
            config = SeedingConfig(source="cc", filter_nonsense_urls=False, **options)
            return {r["url"] for r in await seeder.urls("example.com", config)}

        assert len(await seed(**first_run)) < len(URLS)
        assert await seed() == set(URLS)
        assert index.queries == 2

        # The complete listing is cached, and nothing else is left behind.
        assert await seed() == set(URLS)
        assert index.queries == 2
        assert len(list(seeder.cache_dir.glob("CC-MAIN*"))) == 1
