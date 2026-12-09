import asyncio
import json

import httpx
import pytest

from crawl4ai.async_configs import SeedingConfig
from crawl4ai.async_url_seeder import AsyncUrlSeeder

DOMAIN = "example.test"
ORIGINAL = f"https://{DOMAIN}/original"
UPDATED = f"https://{DOMAIN}/updated"


class SitemapSite:
    def __init__(self):
        self.url = ORIGINAL
        self.lastmod = "2026-01-01"
        self.requests = []

    def handle(self, request):
        self.requests.append((request.method, request.url.path))
        if request.url.path != "/sitemap.xml":
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")
        if request.method == "HEAD":
            return httpx.Response(200)
        assert request.method == "GET"
        return httpx.Response(
            200,
            text=(
                f"<urlset><url><loc>{self.url}</loc><lastmod>{self.lastmod}</lastmod>"
                "</url></urlset>"
            ),
        )

    def client(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))


def seeder_for(client, directory):
    return AsyncUrlSeeder(
        client=client, base_directory=directory, cache_root=directory / "cache"
    )


@pytest.mark.parametrize("ttl", [168, 0])
def test_ttl_only_cache_hit_avoids_sitemap_download(tmp_path, ttl):
    async def run():
        site = SitemapSite()
        config = SeedingConfig(
            source="sitemap", cache_ttl_hours=ttl, validate_sitemap_lastmod=False
        )
        async with site.client() as client:
            seeder = seeder_for(client, tmp_path)
            assert [row["url"] for row in await seeder.urls(DOMAIN, config)] == [
                ORIGINAL
            ]
        assert site.requests == [("HEAD", "/sitemap.xml"), ("GET", "/sitemap.xml")]
        site.requests.clear()
        site.url = UPDATED

        # Open a new instance to verify use of the on-disk cache.
        async with site.client() as client:
            seeder = seeder_for(client, tmp_path)
            assert [row["url"] for row in await seeder.urls(DOMAIN, config)] == [
                ORIGINAL
            ]

        assert site.requests == []

    asyncio.run(run())


@pytest.mark.parametrize("refresh", ["force", "expiry", "corruption", "lastmod"])
def test_sitemap_refresh_paths_still_fetch(tmp_path, refresh):
    async def run():
        site = SitemapSite()
        config = SeedingConfig(source="sitemap", validate_sitemap_lastmod=False)
        async with site.client() as client:
            seeder = seeder_for(client, tmp_path)
            assert [row["url"] for row in await seeder.urls(DOMAIN, config)] == [
                ORIGINAL
            ]
            (cache_file,) = seeder.cache_dir.glob("sitemap_*.json")
            if refresh == "force":
                config.force = True
            elif refresh == "expiry":
                data = json.loads(cache_file.read_text(encoding="utf-8"))
                data["created_at"] = "2000-01-01T00:00:00Z"
                cache_file.write_text(json.dumps(data), encoding="utf-8")
            elif refresh == "corruption":
                cache_file.write_text("not JSON", encoding="utf-8")
            else:
                config.validate_sitemap_lastmod = True

            site.url = UPDATED
            site.lastmod = "2026-02-01"
            site.requests.clear()
            assert [row["url"] for row in await seeder.urls(DOMAIN, config)] == [
                UPDATED
            ]
            assert site.requests == [("HEAD", "/sitemap.xml"), ("GET", "/sitemap.xml")]

    asyncio.run(run())
