"""An LLMConfig provider with an unknown prefix must be kept, not swapped (#2675).

Without an api_token, a provider whose prefix isn't in PROVIDER_MODELS_PREFIXES
(e.g. nvidia_nim/...) was replaced by the default OpenAI provider and
OPENAI_API_KEY, so the crawl silently used a different model and key.
"""

from crawl4ai import LLMConfig


def test_unknown_provider_is_kept_without_openai_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai")
    cfg = LLMConfig(provider="nvidia_nim/meta/llama-3.1-8b-instruct")
    assert cfg.provider == "nvidia_nim/meta/llama-3.1-8b-instruct"
    # None lets LiteLLM read the provider's own env var
    assert cfg.api_token is None


def test_known_provider_still_gets_its_key():
    assert LLMConfig(provider="ollama/llama3").api_token == "no-token-needed"
