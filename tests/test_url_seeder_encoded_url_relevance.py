"""
AsyncUrlSeeder scores a URL by its text when the page has no head data.
Sitemaps list non-ASCII URLs percent-encoded, so the query has to be compared
with the decoded URL parts.

All tests run without network access: the sitemap and page fetches are stubbed.
"""

from urllib.parse import quote

import pytest
import pytest_asyncio

from crawl4ai.async_configs import SeedingConfig
from crawl4ai.async_url_seeder import AsyncUrlSeeder


@pytest_asyncio.fixture
async def seeder(tmp_path):
    s = AsyncUrlSeeder(base_directory=tmp_path, cache_root=tmp_path / "cache")
    yield s
    await s.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("word", ["Москва", "東京", "café", "machine learning"])
@pytest.mark.parametrize("template", ["https://example.com/wiki/{}", "https://example.com/search?q={}"])
async def test_encoded_url_scores_like_the_readable_one(seeder, word, template):
    readable = seeder._calculate_url_relevance_score(word, template.format(word))
    encoded = seeder._calculate_url_relevance_score(word, template.format(quote(word)))

    assert readable > 0.5
    assert encoded == readable


@pytest.mark.asyncio
async def test_encoded_slash_does_not_split_a_path_part(seeder):
    score = seeder._calculate_url_relevance_score
    encoded = score("ac/dc", "https://example.com/ac%2Fdc")

    assert encoded > score("ac/dc", "https://example.com/ac/dc")


@pytest.mark.asyncio
async def test_seeding_keeps_the_matching_encoded_url(seeder):
    match = "https://example.com/wiki/" + quote("Москва")
    other = "https://example.com/wiki/" + quote("Погода")

    async def fake_sitemaps(domain, pattern, force=False):
        for url in (other, match):
            yield url

    async def fake_fetch_head(url, timeout):
        return True, "<html><head></head></html>", url

    seeder._from_sitemaps = fake_sitemaps
    seeder._fetch_head = fake_fetch_head
    config = SeedingConfig(
        source="sitemap",
        extract_head=True,
        query="москва",
        scoring_method="bm25",
        score_threshold=0.3,
        force=True,
        verbose=False,
    )

    results = await seeder.urls("example.com", config)

    assert [r["url"] for r in results] == [match]
