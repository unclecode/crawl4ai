import json
from types import SimpleNamespace

import pytest

from crawl4ai import LLMConfig, content_filter_strategy
from crawl4ai.content_filter_strategy import LLMContentFilter


@pytest.fixture
def content_filter(tmp_path, monkeypatch):
    monkeypatch.setattr(content_filter_strategy, "get_home_folder", lambda: tmp_path)
    return LLMContentFilter(
        llm_config=LLMConfig(provider="openai/unused", api_token="test-token"),
        chunk_token_threshold=1,
        overlap_rate=0,
        word_token_rate=1,
        ignore_cache=False,
    )


def completion(content, finish_reason="stop"):
    return SimpleNamespace(
        usage=SimpleNamespace(
            completion_tokens=1,
            prompt_tokens=2,
            total_tokens=3,
            completion_tokens_details=None,
            prompt_tokens_details=None,
        ),
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=content), finish_reason=finish_reason
            )
        ],
    )


@pytest.mark.parametrize("failure", ["exception", "length", "missing_closing_tag"])
def test_partial_content_filter_result_is_not_cached(
    tmp_path, monkeypatch, content_filter, failure
):
    html = "<p>AlphaReference</p> <p>BetaHandbook</p>"
    calls = []
    first_attempt = True

    def complete(provider, prompt, api_token, **kwargs):
        second_chunk = "BetaHandbook" in prompt
        calls.append(second_chunk)
        if not second_chunk:
            assert "AlphaReference" in prompt
            return completion("<content>First chapter</content>")
        if not first_attempt:
            return completion("<content>Second chapter</content>")
        if failure == "exception":
            raise RuntimeError("Temporary provider failure")
        if failure == "length":
            return completion("<content>Partial chapter</content>", "length")
        return completion("<content>Partial chapter")

    monkeypatch.setattr(
        content_filter_strategy, "perform_completion_with_backoff", complete
    )

    first_result = content_filter.filter_content(html)
    cache_dir = tmp_path / "llm_cache" / "content_filter"
    assert not list(cache_dir.glob("*.json")), first_result
    assert first_result == ["First chapter"]
    assert sorted(calls) == [False, True]

    first_attempt = False
    expected = ["First chapter", "Second chapter"]
    assert content_filter.filter_content(html) == expected
    (cache_file,) = cache_dir.glob("*.json")
    assert json.loads(cache_file.read_text())["blocks"] == expected
    assert sorted(calls) == [False, False, True, True]

    assert content_filter.filter_content(html) == expected
    assert len(calls) == 4


def test_complete_empty_filter_result_can_be_cached(
    tmp_path, monkeypatch, content_filter
):
    def complete(*args, **kwargs):
        return completion("<content> \n </content>")

    monkeypatch.setattr(
        content_filter_strategy, "perform_completion_with_backoff", complete
    )

    assert content_filter.filter_content("<p>Ignored</p>") == []
    cache_dir = tmp_path / "llm_cache" / "content_filter"
    (cache_file,) = cache_dir.glob("*.json")
    assert json.loads(cache_file.read_text())["blocks"] == []
