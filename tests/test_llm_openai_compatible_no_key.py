"""openai/<model> + base_url must work against a keyless local server.

With no api_token and no OPENAI_API_KEY, LLMConfig left api_token as None, and
the OpenAI client refused to call a local OpenAI-compatible server (LM Studio,
vLLM, llama.cpp, ...) with "Missing credentials" before any request was sent.
"""

from crawl4ai import LLMConfig
from crawl4ai.config import PROVIDER_MODELS_PREFIXES


def test_openai_compatible_base_url_without_key_gets_placeholder(monkeypatch):
    monkeypatch.setitem(PROVIDER_MODELS_PREFIXES, "openai", None)
    cfg = LLMConfig(provider="openai/qwen3.5-4b", base_url="http://localhost:8000/v1")
    assert cfg.api_token == "no-token-needed"
    assert cfg.provider == "openai/qwen3.5-4b"


def test_openai_key_from_env_is_kept_with_base_url(monkeypatch):
    monkeypatch.setitem(PROVIDER_MODELS_PREFIXES, "openai", "sk-env")
    cfg = LLMConfig(provider="openai/gpt-4o-mini", base_url="https://proxy.example/v1")
    assert cfg.api_token == "sk-env"


def test_explicit_token_is_kept_with_base_url(monkeypatch):
    monkeypatch.setitem(PROVIDER_MODELS_PREFIXES, "openai", None)
    cfg = LLMConfig(provider="openai/qwen3.5-4b", api_token="sk-local", base_url="http://localhost:8000/v1")
    assert cfg.api_token == "sk-local"


def test_openai_without_base_url_still_has_no_token(monkeypatch):
    monkeypatch.setitem(PROVIDER_MODELS_PREFIXES, "openai", None)
    assert LLMConfig(provider="openai/gpt-4o-mini").api_token is None


def test_unknown_provider_with_base_url_is_unchanged():
    cfg = LLMConfig(provider="hosted_vllm/qwen3.5-4b", base_url="http://localhost:8000/v1")
    assert cfg.api_token is None
