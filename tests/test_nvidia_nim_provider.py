"""Tests for issue #2675: NVIDIA NIM as a named LLM provider prefix.

LLMConfig(provider="nvidia_nim/<model>") used to silently fall back to the
default OpenAI provider because "nvidia_nim" was missing from
PROVIDER_MODELS_PREFIXES. With the entry present, the key is read from
NVIDIA_NIM_API_KEY (or NVIDIA_API_KEY as a fallback) and the provider is
kept as given. No live key, GPU, or server is needed: these tests only
construct LLMConfig, never call the model.
"""

import json
import os
import subprocess
import sys
import tempfile

from crawl4ai import LLMConfig
from crawl4ai.config import PROVIDER_MODELS_PREFIXES

PROVIDER = "nvidia_nim/meta/llama-3.1-70b-instruct"

_SNIPPET = (
    "import json; from crawl4ai import LLMConfig; "
    "cfg = LLMConfig(provider='nvidia_nim/meta/llama-3.1-70b-instruct'); "
    "print(json.dumps({'provider': cfg.provider, 'api_token': cfg.api_token}))"
)


def _resolve_in_subprocess(env_vars):
    """Fresh-import LLMConfig with exactly the given env vars set.

    A subprocess is needed because PROVIDER_MODELS_PREFIXES reads the
    environment at import time; the temp cwd also keeps load_dotenv() from
    picking up a stray .env in the checkout.
    """
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": repo_root,
    }
    if "HOME" in os.environ:
        env["HOME"] = os.environ["HOME"]
    env.update(env_vars)
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run(
            [sys.executable, "-c", _SNIPPET],
            env=env,
            cwd=tmp,
            capture_output=True,
            text=True,
            timeout=180,
        )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip())


def test_nvidia_nim_prefix_registered():
    assert "nvidia_nim" in PROVIDER_MODELS_PREFIXES


def test_nvidia_nim_key_from_nim_env_var():
    resolved = _resolve_in_subprocess({"NVIDIA_NIM_API_KEY": "nim-test-key"})
    assert resolved["provider"] == PROVIDER
    assert resolved["api_token"] == "nim-test-key"


def test_nvidia_nim_key_falls_back_to_nvidia_api_key():
    resolved = _resolve_in_subprocess({"NVIDIA_API_KEY": "nv-test-key"})
    assert resolved["provider"] == PROVIDER
    assert resolved["api_token"] == "nv-test-key"


def test_nvidia_nim_key_prefers_nim_env_var():
    resolved = _resolve_in_subprocess(
        {"NVIDIA_NIM_API_KEY": "nim-key", "NVIDIA_API_KEY": "nv-key"}
    )
    assert resolved["provider"] == PROVIDER
    assert resolved["api_token"] == "nim-key"


def test_nvidia_nim_provider_kept_without_key():
    resolved = _resolve_in_subprocess({})
    assert resolved["provider"] == PROVIDER
    assert resolved["api_token"] is None


def test_explicit_api_token_still_wins():
    cfg = LLMConfig(provider=PROVIDER, api_token="explicit-key")
    assert cfg.provider == PROVIDER
    assert cfg.api_token == "explicit-key"


def test_env_prefix_token_still_works(monkeypatch):
    monkeypatch.setenv("MY_NIM_KEY", "from-env")
    cfg = LLMConfig(provider=PROVIDER, api_token="env:MY_NIM_KEY")
    assert cfg.api_token == "from-env"
