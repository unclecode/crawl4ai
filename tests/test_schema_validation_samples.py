import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from crawl4ai.extraction_strategy import JsonElementExtractionStrategy
from crawl4ai.models import TokenUsage


@pytest.mark.asyncio
@pytest.mark.parametrize("schema_type", ["CSS", "XPATH"])
@pytest.mark.parametrize(
    "first_page",
    [
        '<article><p class="maker">Acme</p></article>',
        '<article><p class="maker">Acme</p><p class="color">Blue</p></article>',
    ],
    ids=["equal-field-count", "more-fields-on-failed-page"],
)
async def test_schema_valid_on_later_sample_needs_no_refinement(
    monkeypatch, schema_type, first_page
):
    is_xpath = schema_type == "XPATH"
    schema = {
        "name": "products",
        "baseSelector": "//article" if is_xpath else "article",
        "fields": [
            {
                "name": name,
                "selector": xpath if is_xpath else css,
                "type": "text",
            }
            for name, css, xpath in (
                ("title", "h2", ".//h2"),
                ("maker", ".maker", ".//p[@class='maker']"),
                ("color", ".color", ".//p[@class='color']"),
            )
        ],
    }
    retry_schema = {
        **schema,
        "baseSelector": "//aside" if is_xpath else "aside",
    }
    fetched = [
        SimpleNamespace(success=True, status_code=200, html=first_page),
        SimpleNamespace(
            success=True,
            status_code=200,
            html="<article><h2>Widget</h2></article>",
        ),
    ]
    crawler = MagicMock()
    crawler.__aenter__.return_value.arun_many = AsyncMock(return_value=fetched)
    monkeypatch.setattr(
        "crawl4ai.async_webcrawler.AsyncWebCrawler", lambda **_: crawler
    )

    def response(result):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(message=SimpleNamespace(content=json.dumps(result)))
            ],
            usage=SimpleNamespace(
                prompt_tokens=100, completion_tokens=50, total_tokens=150
            ),
        )

    completion = AsyncMock(side_effect=[response(schema), response(retry_schema)])
    monkeypatch.setattr("crawl4ai.utils.aperform_completion_with_backoff", completion)
    usage = TokenUsage()
    result = await JsonElementExtractionStrategy.agenerate_schema(
        url=["https://example.com/first", "https://example.com/second"],
        schema_type=schema_type,
        target_json_example={"title": "Widget"},
        llm_config=SimpleNamespace(provider="fixture", api_token=None, base_url=None),
        validate=True,
        max_refinements=1,
        usage=usage,
    )

    assert result == schema
    completion.assert_awaited_once()
    assert usage.total_tokens == 150
