"""A rejected proxy string must not be echoed: it may carry credentials."""

import pytest

from crawl4ai import BrowserConfig, CrawlerRunConfig
from crawl4ai.async_configs import ProxyConfig
from crawl4ai.proxy_strategy import ProxyConfig as LegacyProxyConfig

SECRET = "S3cr3tPw"

# Strings with credentials that from_string() refuses.
REJECTED = [
    # colon form with a ":" inside the password -> 5 parts
    f"10.0.0.1:8080:alice:{SECRET}:x",
    # credentials without a scheme
    f"alice:{SECRET}@10.0.0.1:8080",
    # password only, three parts
    f"10.0.0.1:8080:{SECRET}",
]


@pytest.mark.parametrize("proxy_str", REJECTED)
@pytest.mark.parametrize("cls", [ProxyConfig, LegacyProxyConfig])
def test_from_string_error_hides_value(cls, proxy_str):
    with pytest.raises(ValueError, match="Invalid proxy string format") as exc:
        cls.from_string(proxy_str)
    assert SECRET not in str(exc.value)
    assert "alice" not in str(exc.value)


@pytest.mark.parametrize("proxy_str", REJECTED)
def test_config_constructors_hide_value(proxy_str):
    for build in (
        lambda: BrowserConfig(proxy_config=proxy_str),
        lambda: BrowserConfig(proxy=proxy_str),
        lambda: CrawlerRunConfig(proxy_config=proxy_str),
        lambda: CrawlerRunConfig(proxy_config=[proxy_str]),
    ):
        with pytest.raises(ValueError) as exc:
            build()
        assert SECRET not in str(exc.value)


@pytest.mark.parametrize("cls", [ProxyConfig, LegacyProxyConfig])
def test_from_env_does_not_print_credentials(cls, monkeypatch, capsys):
    monkeypatch.setenv("C4AI_TEST_PROXIES", ",".join(REJECTED))
    assert cls.from_env("C4AI_TEST_PROXIES") == []
    out = capsys.readouterr()
    assert "Error loading proxies" in out.out
    assert SECRET not in out.out + out.err


def test_valid_strings_still_parse():
    pc = ProxyConfig.from_string(f"10.0.0.1:8080:alice:{SECRET}")
    assert (pc.server, pc.username, pc.password) == (
        "http://10.0.0.1:8080",
        "alice",
        SECRET,
    )
    pc = ProxyConfig.from_string(f"http://alice:{SECRET}@10.0.0.1:8080")
    assert (pc.server, pc.username, pc.password) == (
        "http://10.0.0.1:8080",
        "alice",
        SECRET,
    )
