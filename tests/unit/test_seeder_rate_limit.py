"""hits_per_sec limits requests per second in AsyncUrlSeeder, not concurrency."""
import time

import pytest

from crawl4ai.async_configs import SeedingConfig
from crawl4ai.async_url_seeder import AsyncUrlSeeder

HEAD = "<html><head><title>t</title></head></html>"


@pytest.fixture
def seeder(tmp_path):
    seeder = AsyncUrlSeeder(base_directory=tmp_path, cache_root=tmp_path / "cache")
    seeder.request_times = []

    async def fetch_head(url, timeout):
        seeder.request_times.append(time.monotonic())
        return True, HEAD, url

    async def resolve_head(url):
        seeder.request_times.append(time.monotonic())
        return url

    seeder._fetch_head = fetch_head
    seeder._resolve_head = resolve_head
    return seeder


def use_sitemap(seeder, count):
    async def from_sitemaps(domain, pattern, force=False):
        for i in range(count):
            yield f"https://example.com/page-{i}"

    seeder._from_sitemaps = from_sitemaps


def elapsed(seeder):
    return seeder.request_times[-1] - seeder.request_times[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["extract_head", "live_check"])
async def test_urls_spaces_requests(seeder, mode):
    use_sitemap(seeder, 11)
    config = SeedingConfig(source="sitemap", hits_per_sec=20, concurrency=11, force=True, **{mode: True})
    results = await seeder.urls("example.com", config)
    await seeder.close()

    assert len(results) == 11
    # 10 gaps of 50 ms. The margin covers coarse timers.
    assert elapsed(seeder) >= 0.4


@pytest.mark.asyncio
async def test_extract_head_for_urls_spaces_requests(seeder):
    urls = [f"https://example.com/page-{i}" for i in range(11)]
    config = SeedingConfig(hits_per_sec=20, force=True)
    results = await seeder.extract_head_for_urls(urls, config, concurrency=11)
    await seeder.close()

    assert len(results) == 11
    assert elapsed(seeder) >= 0.4


@pytest.mark.asyncio
async def test_listing_without_requests_is_not_slowed(seeder):
    use_sitemap(seeder, 200)
    config = SeedingConfig(source="sitemap", hits_per_sec=5)
    start = time.monotonic()
    results = await seeder.urls("example.com", config)
    await seeder.close()

    assert len(results) == 200
    assert seeder.request_times == []
    assert time.monotonic() - start < 10  # 40 s if listed URLs used the limit
