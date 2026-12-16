"""Offline unit tests for the nvidia_nim named LLM provider prefix (#2675)."""

import asyncio
import importlib

import litellm
import pytest

import crawl4ai.async_configs as async_configs
import crawl4ai.config as config
from crawl4ai import LLMConfig
from crawl4ai.utils import aperform_completion_with_backoff, perform_completion_with_backoff


def test_nvidia_nim_prefix_registered():
    assert "nvidia_nim" in config.PROVIDER_MODELS_PREFIXES


def test_nvidia_nim_provider_not_overwritten_by_default(monkeypatch):
    monkeypatch.setitem(config.PROVIDER_MODELS_PREFIXES, "nvidia_nim", "nvapi-test-key")
    llm_cfg = LLMConfig(provider="nvidia_nim/meta/llama-3.1-8b-instruct")
    assert llm_cfg.provider == "nvidia_nim/meta/llama-3.1-8b-instruct"
    assert llm_cfg.api_token == "nvapi-test-key"


def test_nvidia_nim_env_var_precedence(monkeypatch):
    try:
        monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-fallback")
        monkeypatch.delenv("NVIDIA_NIM_API_KEY", raising=False)
        importlib.reload(config)
        assert config.PROVIDER_MODELS_PREFIXES["nvidia_nim"] == "nvapi-fallback"

        monkeypatch.setenv("NVIDIA_NIM_API_KEY", "nvapi-primary")
        importlib.reload(config)
        assert config.PROVIDER_MODELS_PREFIXES["nvidia_nim"] == "nvapi-primary"
    finally:
        monkeypatch.undo()
        importlib.reload(config)
        monkeypatch.setattr(async_configs, "PROVIDER_MODELS_PREFIXES", config.PROVIDER_MODELS_PREFIXES)


def test_nvidia_nim_explicit_token_and_base_url():
    llm_cfg = LLMConfig(
        provider="nvidia_nim/meta/llama-3.1-70b-instruct",
        api_token="nvapi-explicit",
        base_url="http://localhost:8000/v1",
    )
    assert llm_cfg.provider == "nvidia_nim/meta/llama-3.1-70b-instruct"
    assert llm_cfg.api_token == "nvapi-explicit"
    assert llm_cfg.base_url == "http://localhost:8000/v1"


@pytest.mark.parametrize("is_async", [False, True])
def test_nvidia_nim_completion_forwards_provider_and_token(monkeypatch, is_async):
    calls = []

    def completion(**kwargs):
        calls.append(kwargs)
        return "response"

    async def acompletion(**kwargs):
        return completion(**kwargs)

    monkeypatch.setattr(litellm, "completion", completion)
    monkeypatch.setattr(litellm, "acompletion", acompletion)

    args = ("nvidia_nim/meta/llama-3.1-8b-instruct", "prompt", "nvapi-test-key")
    if is_async:
        result = asyncio.run(aperform_completion_with_backoff(*args))
    else:
        result = perform_completion_with_backoff(*args)

    assert result == "response"
    assert calls[0]["model"] == "nvidia_nim/meta/llama-3.1-8b-instruct"
    assert calls[0]["api_key"] == "nvapi-test-key"
