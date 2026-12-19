"""Exercise URL ranking with parsed head metadata and no external requests."""

import httpx
import pytest

from crawl4ai import AsyncUrlSeeder, SeedingConfig


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "query,title",
    [
        ("机器学习", "深入机器学习实践"),
        ("機械学習", "機械学習の基礎"),
        ("기계학습", "기계학습입문"),
        ("ภาษาไทย", "การเรียนภาษาไทยเบื้องต้น"),
        ("Python", "A PYTHON tutorial"),
    ],
)
async def test_bm25_keeps_matching_title_above_threshold(tmp_path, query, title):
    titles = {"/news": "Local news", "/tutorial": title, "/sports": "Team scores"}

    def respond(request):
        page_title = titles[request.url.path]
        html = f'<html><head><meta charset="utf-8"><title>{page_title}</title></head></html>'
        return httpx.Response(200, text=html)

    urls = [f"https://example.org{path}" for path in titles]
    config = SeedingConfig(query=query, extract_head=True, score_threshold=0.75)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        seeder = AsyncUrlSeeder(
            client=client, base_directory=tmp_path, cache_root=tmp_path
        )
        results = await seeder.extract_head_for_urls(urls, config=config)

    assert [result["url"] for result in results] == ["https://example.org/tutorial"]
    assert results[0]["head_data"]["title"] == title
