"""Tests for /md filter dispatch and LLM resolution scoping.

Non-LLM markdown filters (raw, fit, bm25) must not resolve an LLM provider or
eagerly construct unused filters. When f=llm is requested without a configured
provider, resolve_llm() must raise LLMProviderNotAllowed (HTTP 400) rather than
crashing with KeyError/AttributeError (HTTP 500).
"""

import api
import crawler_pool
import llm_broker
import pytest
from fastapi import HTTPException
from llm_broker import LLMProviderNotAllowed, resolve_llm
from utils import FilterType

from crawl4ai.models import CrawlResult, MarkdownGenerationResult

pytestmark = pytest.mark.posture


class _StubCrawler:
    def __init__(self):
        self.last_config = None

    async def arun(self, url, config=None, **kwargs):
        self.last_config = config
        return CrawlResult(
            url=url,
            html="<html><body><h1>Title</h1><p>Content</p></body></html>",
            markdown=MarkdownGenerationResult(
                raw_markdown="# Title\n\nContent",
                markdown_with_citations="# Title\n\nContent",
                references_markdown="",
                fit_markdown="# Title\n\nContent",
                fit_html="<p>Content</p>",
            ),
            success=True,
        )


@pytest.fixture
def stub_crawler(monkeypatch):
    crawler = _StubCrawler()

    async def fake_get_crawler(_cfg):
        return crawler

    async def fake_release_crawler(_crawler):
        return None

    monkeypatch.setattr(crawler_pool, "get_crawler", fake_get_crawler)
    monkeypatch.setattr(crawler_pool, "release_crawler", fake_release_crawler)
    monkeypatch.setattr(api, "validate_url_destination", lambda _url: None)
    return crawler


@pytest.mark.asyncio
class TestMarkdownFilterDispatch:
    @pytest.mark.parametrize(
        ("filter_type", "expected_counts"),
        [
            (FilterType.RAW, {"resolve_llm": 0, "prune": 0, "bm25": 0, "llm": 0}),
            (FilterType.FIT, {"resolve_llm": 0, "prune": 1, "bm25": 0, "llm": 0}),
            (FilterType.BM25, {"resolve_llm": 0, "prune": 0, "bm25": 1, "llm": 0}),
            (FilterType.LLM, {"resolve_llm": 1, "prune": 0, "bm25": 0, "llm": 1}),
        ],
        ids=["raw", "fit", "bm25", "llm"],
    )
    async def test_only_selected_filter_is_constructed(
        self, monkeypatch, stub_crawler, filter_type, expected_counts
    ):
        counts = {"resolve_llm": 0, "prune": 0, "bm25": 0, "llm": 0}
        orig_resolve = llm_broker.resolve_llm
        orig_prune = api.PruningContentFilterLXML
        orig_bm25 = api.BM25ContentFilter
        orig_llm = api.LLMContentFilter

        def spy_resolve(*args, **kwargs):
            counts["resolve_llm"] += 1
            return orig_resolve(*args, **kwargs)

        def wrap(name, cls):
            def _ctor(*args, **kwargs):
                counts[name] += 1
                return cls(*args, **kwargs)

            return _ctor

        monkeypatch.setattr(llm_broker, "resolve_llm", spy_resolve)
        monkeypatch.setattr(api, "PruningContentFilterLXML", wrap("prune", orig_prune))
        monkeypatch.setattr(api, "BM25ContentFilter", wrap("bm25", orig_bm25))
        monkeypatch.setattr(api, "LLMContentFilter", wrap("llm", orig_llm))

        out = await api.handle_markdown_request(
            "https://example.com/page",
            filter_type,
            query="topic",
            config={"llm": {"provider": "openai/gpt-6-luna"}},
        )
        assert "Title" in out
        assert counts == expected_counts

    @pytest.mark.parametrize("filter_type", [FilterType.FIT, FilterType.BM25])
    @pytest.mark.parametrize(
        "cfg",
        [{"llm": {"provider": None}}, {"llm": {}}, {}, None],
        ids=["provider-none", "empty-llm", "no-llm-section", "config-none"],
    )
    async def test_non_llm_filters_work_when_llm_not_configured(
        self, stub_crawler, filter_type, cfg
    ):
        out = await api.handle_markdown_request(
            "https://example.com/page",
            filter_type,
            query="topic",
            config=cfg,
        )
        assert "Title" in out

    @pytest.mark.parametrize("filter_type", [FilterType.FIT, FilterType.BM25])
    async def test_non_llm_filters_ignore_disallowed_provider_field(
        self, stub_crawler, filter_type
    ):
        out = await api.handle_markdown_request(
            "https://example.com/page",
            filter_type,
            query="topic",
            config={"llm": {"provider": "openai/gpt-6-luna"}},
            provider="groq/llama-3.1-8b-instant",
        )
        assert "Title" in out

    @pytest.mark.parametrize(
        "cfg",
        [{"llm": {"provider": None}}, {"llm": {}}, {}, None],
        ids=["provider-none", "empty-llm", "no-llm-section", "config-none"],
    )
    async def test_llm_filter_returns_400_when_no_provider_configured(
        self, stub_crawler, cfg
    ):
        with pytest.raises(HTTPException) as exc_info:
            await api.handle_markdown_request(
                "https://example.com/page",
                FilterType.LLM,
                query="summarize",
                config=cfg,
            )
        assert exc_info.value.status_code == 400

    async def test_llm_filter_preserves_explicit_zero_temperature(
        self, monkeypatch, stub_crawler
    ):
        monkeypatch.setenv("LLM_TEMPERATURE", "0.7")
        await api.handle_markdown_request(
            "https://example.com/page",
            FilterType.LLM,
            query="summarize",
            config={"llm": {"provider": "openai/gpt-6-luna"}},
            temperature=0.0,
        )
        cf = stub_crawler.last_config.markdown_generator.content_filter
        assert cf.llm_config.temperature == 0.0


class TestMarkdownEndpointHttp:
    @pytest.mark.parametrize("filter_name", ["fit", "bm25"])
    def test_md_endpoint_allows_fit_and_bm25_with_other_provider_param(
        self, stock_client, stub_crawler, filter_name
    ):
        from auth import create_access_token

        headers = {"Authorization": f"Bearer {create_access_token({'sub': 'u@x.com'})}"}
        r = stock_client.post(
            "/md",
            json={
                "url": "https://example.com/page",
                "f": filter_name,
                "q": "topic",
                "provider": "groq/llama-3.1-8b-instant",
            },
            headers=headers,
        )
        assert r.status_code == 200, r.text
        assert r.json()["success"] is True


class TestResolveLlmMissingProvider:
    @pytest.mark.parametrize(
        "cfg",
        [
            {"llm": {"provider": None}},
            {"llm": {"provider": ""}},
            {"llm": {}},
            {},
            None,
        ],
        ids=["none", "empty-str", "missing-key", "no-llm", "config-none"],
    )
    def test_resolve_llm_raises_not_allowed_when_unconfigured(self, cfg):
        with pytest.raises(LLMProviderNotAllowed):
            resolve_llm(cfg, None)
