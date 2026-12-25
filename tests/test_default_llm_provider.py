"""The default LLM must still work after OpenAI shuts down gpt-4o (#2584).

gpt-6-luna, the new default, rejects any temperature but 1, so no default
temperature may be sent; a temperature the caller sets must still go through.
"""

import asyncio

import litellm
import pytest
from lxml import html as lxml_html

from crawl4ai import LLMConfig, LLMContentFilter, LLMExtractionStrategy, LLMTableExtraction
from crawl4ai.config import DEFAULT_PROVIDER
from crawl4ai.utils import aperform_completion_with_backoff, perform_completion_with_backoff


def test_default_provider_is_not_shut_down():
    assert "gpt-4o" not in DEFAULT_PROVIDER
    assert LLMConfig().provider == DEFAULT_PROVIDER


@pytest.fixture
def sent(monkeypatch):
    calls = []

    def completion(**kwargs):
        calls.append(kwargs)
        return "response"

    async def acompletion(**kwargs):
        return completion(**kwargs)

    monkeypatch.setattr(litellm, "completion", completion)
    monkeypatch.setattr(litellm, "acompletion", acompletion)
    return calls


def _call(is_async, extra_args=None):
    args = ("openai/gpt-6-luna", "prompt", "key")
    if is_async:
        return asyncio.run(aperform_completion_with_backoff(*args, extra_args=extra_args))
    return perform_completion_with_backoff(*args, extra_args=extra_args)


@pytest.mark.parametrize("is_async", [False, True])
def test_no_default_temperature_is_sent(sent, is_async):
    _call(is_async)
    assert "temperature" not in sent[0]


@pytest.mark.parametrize("is_async", [False, True])
def test_caller_temperature_is_sent(sent, is_async):
    _call(is_async, extra_args={"temperature": 0.2})
    assert sent[0]["temperature"] == 0.2


STRATEGY_CALLS = {
    "extract": lambda cfg, **kw: LLMExtractionStrategy(llm_config=cfg, apply_chunking=False, **kw).extract("u", 0, "text"),
    "aextract": lambda cfg, **kw: asyncio.run(
        LLMExtractionStrategy(llm_config=cfg, apply_chunking=False, **kw).aextract("u", 0, "text")
    ),
    "content_filter": lambda cfg, **kw: LLMContentFilter(llm_config=cfg, **kw).filter_content("<p>text</p>"),
    "table": lambda cfg, **kw: LLMTableExtraction(llm_config=cfg, max_tries=1, **kw).extract_tables(
        lxml_html.fromstring("<table><tr><th>a</th></tr><tr><td>1</td></tr></table>")
    ),
}


@pytest.mark.parametrize("call", STRATEGY_CALLS.values(), ids=STRATEGY_CALLS.keys())
def test_llm_config_sampling_is_sent(sent, call):
    call(LLMConfig(DEFAULT_PROVIDER, "key", temperature=0.2, max_tokens=64))
    assert sent[0]["temperature"] == 0.2
    assert sent[0]["max_tokens"] == 64


@pytest.mark.parametrize("call", STRATEGY_CALLS.values(), ids=STRATEGY_CALLS.keys())
def test_extra_args_win_over_llm_config(sent, call):
    call(LLMConfig(DEFAULT_PROVIDER, "key", temperature=0.2), extra_args={"temperature": 0.7})
    assert sent[0]["temperature"] == 0.7
