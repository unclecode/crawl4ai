"""The /md cache is keyed by URL, while filtering depends on each request."""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from crawl4ai import AsyncWebCrawler
from crawl4ai.models import CrawlResult, MarkdownGenerationResult

URL = "https://example.invalid/articles"
TOPICS = ("orchids", "glaciers", "galaxies", "ceramics", "bicycles", "bridges")
HTML = (
    '<html><head><base href="../guides/"></head><body><article>'
    + "".join(
        f"<p>Our field guide covers {topic} with detailed notes about "
        f'<a href="info">{topic}</a> and observations from around the world.</p>'
        for topic in TOPICS
    )
    + "</article></body></html>"
)


@pytest.fixture
def request_markdown(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "deploy/docker")
    )
    api = pytest.importorskip("api", reason="Docker server dependencies not installed")
    import crawler_pool

    api_config = {"llm": {"provider": "openai/test", "api_key": "unused"}}
    crawler = AsyncWebCrawler(verbose=False)
    monkeypatch.setattr(api, "validate_url_destination", lambda url: None)
    monkeypatch.setattr(crawler_pool, "get_crawler", AsyncMock(return_value=crawler))
    monkeypatch.setattr(crawler_pool, "release_crawler", AsyncMock())

    async def request(mode, query=None, status="hit", saved=""):
        result = CrawlResult(
            url=URL,
            redirected_url="https://example.invalid/new/section/page",
            html=HTML,
            success=True,
            cache_status=status,
            markdown=MarkdownGenerationResult(
                raw_markdown="raw",
                markdown_with_citations="",
                references_markdown="",
                fit_markdown=saved,
            ),
        )
        crawler.arun = AsyncMock(return_value=result)
        return await api.handle_markdown_request(
            URL, api.FilterType(mode), query, cache="1", config=api_config
        )

    return request


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["hit", "hit_validated", "hit_fallback"])
async def test_cached_bm25_uses_the_current_query(request_markdown, status):
    first = await request_markdown("bm25", "orchids", status)
    second = await request_markdown("bm25", "glaciers", status, saved=first)

    assert "orchids" in first and "glaciers" not in first
    assert "glaciers" in second and "orchids" not in second


@pytest.mark.asyncio
async def test_fit_replaces_a_cached_query_result(request_markdown):
    result = await request_markdown("fit", saved="orchids")

    assert "orchids" in result and "glaciers" in result
    assert "https://example.invalid/new/guides/info" in result


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode,status,expected",
    [("raw", "hit", "raw"), ("llm", "hit", "saved"), ("fit", "miss", "saved")],
)
async def test_other_results_are_not_reprocessed(
    request_markdown, monkeypatch, mode, status, expected
):
    process = AsyncMock(side_effect=AssertionError("unexpected reprocessing"))
    monkeypatch.setattr(AsyncWebCrawler, "aprocess_html", process)

    assert await request_markdown(mode, status=status, saved="saved") == expected
    process.assert_not_awaited()
