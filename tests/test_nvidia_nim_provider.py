"""Offline tests for the NVIDIA NIM (nvidia_nim) LLM provider prefix (#2675)."""

import asyncio
import importlib

import litellm
import pytest

import crawl4ai.config as config_module
from crawl4ai import LLMConfig
from crawl4ai.config import PROVIDER_API_KEY_ENV_VARS, PROVIDER_MODELS_PREFIXES
from crawl4ai.async_configs import Provenance
from crawl4ai.utils import aperform_completion_with_backoff, perform_completion_with_backoff


def test_nvidia_nim_prefix_registered():
    assert "nvidia_nim" in PROVIDER_MODELS_PREFIXES
    assert PROVIDER_API_KEY_ENV_VARS["nvidia_nim"] == ("NVIDIA_NIM_API_KEY", "NVIDIA_API_KEY")


def test_nvidia_nim_provider_preserved_without_api_token(monkeypatch):
    monkeypatch.delenv("NVIDIA_NIM_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.setitem(PROVIDER_MODELS_PREFIXES, "nvidia_nim", None)

    provider = "nvidia_nim/meta/llama-3.1-8b-instruct"
    cfg = LLMConfig(provider=provider)
    assert cfg.provider == provider
    assert cfg.api_token is None


def test_nvidia_nim_env_var_precedence(monkeypatch):
    monkeypatch.setitem(PROVIDER_MODELS_PREFIXES, "nvidia_nim", None)
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-fallback")
    monkeypatch.delenv("NVIDIA_NIM_API_KEY", raising=False)

    cfg = LLMConfig(provider="nvidia_nim/meta/llama-3.1-8b-instruct")
    assert cfg.provider == "nvidia_nim/meta/llama-3.1-8b-instruct"
    assert cfg.api_token == "nvapi-fallback"

    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "nvapi-primary")
    cfg = LLMConfig(provider="nvidia_nim/meta/llama-3.1-8b-instruct")
    assert cfg.api_token == "nvapi-primary"


def test_nvidia_nim_import_time_env_resolution(monkeypatch):
    try:
        monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-from-nvidia-key")
        monkeypatch.delenv("NVIDIA_NIM_API_KEY", raising=False)
        reloaded = importlib.reload(config_module)
        assert reloaded.PROVIDER_MODELS_PREFIXES["nvidia_nim"] == "nvapi-from-nvidia-key"

        monkeypatch.setenv("NVIDIA_NIM_API_KEY", "nvapi-from-nim-key")
        reloaded = importlib.reload(config_module)
        assert reloaded.PROVIDER_MODELS_PREFIXES["nvidia_nim"] == "nvapi-from-nim-key"
    finally:
        monkeypatch.delenv("NVIDIA_NIM_API_KEY", raising=False)
        monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
        importlib.reload(config_module)


def test_nvidia_nim_explicit_token_and_self_hosted_base_url(monkeypatch):
    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "nvapi-env")
    cfg = LLMConfig(
        provider="nvidia_nim/meta/llama-3.1-70b-instruct",
        api_token="nvapi-explicit",
        base_url="http://localhost:8000/v1",
    )
    assert cfg.provider == "nvidia_nim/meta/llama-3.1-70b-instruct"
    assert cfg.api_token == "nvapi-explicit"
    assert cfg.base_url == "http://localhost:8000/v1"


def test_nvidia_nim_untrusted_provenance_never_reads_env(monkeypatch):
    monkeypatch.setenv("NVIDIA_NIM_API_KEY", "nvapi-secret")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-secret-2")
    cfg = LLMConfig(
        provider="nvidia_nim/meta/llama-3.1-8b-instruct",
        provenance=Provenance.UNTRUSTED,
    )
    assert cfg.provider == "nvidia_nim/meta/llama-3.1-8b-instruct"
    assert cfg.api_token is None


@pytest.mark.parametrize("is_async", [False, True])
def test_nvidia_nim_forwarded_to_litellm(monkeypatch, is_async):
    calls = []

    def completion(**kwargs):
        calls.append(kwargs)
        return "response"

    async def acompletion(**kwargs):
        return completion(**kwargs)

    monkeypatch.setattr(litellm, "completion", completion)
    monkeypatch.setattr(litellm, "acompletion", acompletion)
    monkeypatch.setitem(PROVIDER_MODELS_PREFIXES, "nvidia_nim", None)
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-test-key")

    cfg = LLMConfig(
        provider="nvidia_nim/meta/llama-3.1-8b-instruct",
        base_url="http://nim.internal:8000/v1",
    )
    if is_async:
        asyncio.run(
            aperform_completion_with_backoff(
                cfg.provider, "hello", cfg.api_token, base_url=cfg.base_url
            )
        )
    else:
        perform_completion_with_backoff(
            cfg.provider, "hello", cfg.api_token, base_url=cfg.base_url
        )

    assert len(calls) == 1
    assert calls[0]["model"] == "nvidia_nim/meta/llama-3.1-8b-instruct"
    assert calls[0]["api_key"] == "nvapi-test-key"
    assert calls[0]["base_url"] == "http://nim.internal:8000/v1"
