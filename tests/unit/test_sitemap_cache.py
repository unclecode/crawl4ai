import json

import httpx
import pytest

from crawl4ai.async_url_seeder import AsyncUrlSeeder


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "update",
    [
        None,
        {"created_at": None},
        {"created_at": "2026-01-01T00:00:00"},
        {"sitemap_lastmod": 123},
        {"urls": []},
        {"urls": "x"},
        {"urls": [None]},
        {"url_count": 2},
        {},
    ],
)
async def test_sitemap_cache_recovery(tmp_path, update):
    loc = "https://example.test/old"

    def handler(request):
        body = f"<urlset><url><loc>{loc}</loc><lastmod>2025-01-01</lastmod></url></urlset>"
        return httpx.Response(200, text=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        seeder = AsyncUrlSeeder(
            client=client, base_directory=tmp_path, cache_root=tmp_path / "heads"
        )

        async def collect():
            return [url async for url in seeder._from_sitemaps("example.test", "*")]

        assert await collect() == [loc]
        path = next(seeder.cache_dir.glob("sitemap_*.json"))
        data = json.loads(path.read_text())
        path.write_text(json.dumps(None if update is None else {**data, **update}))

        loc = "https://example.test/new"
        # An unchanged valid entry should still win over the new response.
        expected = data["urls"] if update == {} else [loc]
        assert await collect() == expected
        assert json.loads(path.read_text())["urls"] == expected
