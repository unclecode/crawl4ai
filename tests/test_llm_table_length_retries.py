import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from lxml import html

from crawl4ai import LLMConfig, LLMTableExtraction
from crawl4ai import table_extraction


def _completion(content, finish_reason):
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content), finish_reason=finish_reason
            )
        ]
    )


@pytest.fixture(params=[False, True], ids=["whole-table", "chunk"])
def strategy(request, monkeypatch):
    monkeypatch.setattr(table_extraction, "time", SimpleNamespace(sleep=Mock()))
    return LLMTableExtraction(
        llm_config=LLMConfig(provider="openai/gpt-4o-mini", api_token="test-token"),
        enable_chunking=request.param,
        chunk_token_threshold=1,
    )


@pytest.fixture
def table_html():
    return html.fromstring("<div><table><tr><td>Paris</td></tr></table></div>")


@pytest.fixture
def table_json():
    return json.dumps([{"headers": [], "rows": [["Paris"]]}])


@pytest.mark.parametrize("complete_json", [False, True], ids=["cut-json", "valid-json"])
def test_output_limit_stops_identical_retries(
    monkeypatch, strategy, table_html, table_json, complete_json
):
    content = table_json if complete_json else table_json[:-3]
    completion = Mock(return_value=_completion(content, "length"))
    monkeypatch.setattr(table_extraction, "perform_completion_with_backoff", completion)

    tables = strategy.extract_tables(table_html)

    assert completion.call_count == 1
    assert tables == []


def test_malformed_normal_reply_can_retry(
    monkeypatch, strategy, table_html, table_json
):
    completion = Mock(
        side_effect=[_completion("[", "stop"), _completion(table_json, "stop")]
    )
    monkeypatch.setattr(table_extraction, "perform_completion_with_backoff", completion)

    tables = strategy.extract_tables(table_html)

    assert completion.call_count == 2
    assert [table["rows"] for table in tables] == [[["Paris"]]]
