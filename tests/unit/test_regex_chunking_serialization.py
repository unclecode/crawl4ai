"""Check the JSON sent by CrawlerRunConfig.dump() for RegexChunking."""

import json

import pytest

from crawl4ai import CrawlerRunConfig, RegexChunking
from crawl4ai.async_configs import Provenance, UntrustedConfigError


def _dump(strategy):
    config = CrawlerRunConfig(chunking_strategy=strategy)
    return json.loads(json.dumps(config.dump()))


@pytest.mark.parametrize("strategy", [RegexChunking(), None])
def test_default_chunking_loads_from_an_untrusted_request(strategy):
    data = _dump(strategy)
    loaded = CrawlerRunConfig.load(data, provenance=Provenance.UNTRUSTED)

    assert loaded.chunking_strategy.chunk("one\n\ntwo") == ["one", "two"]


@pytest.mark.parametrize("patterns", [[], [r"\|"]])
def test_custom_patterns_round_trip_only_for_trusted_callers(patterns):
    data = _dump(RegexChunking(patterns=patterns))
    loaded = CrawlerRunConfig.load(data, provenance=Provenance.TRUSTED)

    assert loaded.chunking_strategy.patterns == patterns
    with pytest.raises(UntrustedConfigError, match="patterns"):
        CrawlerRunConfig.load(data, provenance=Provenance.UNTRUSTED)


def test_untrusted_requests_cannot_supply_even_the_builtin_pattern():
    data = _dump(RegexChunking())
    data["params"]["chunking_strategy"]["params"]["patterns"] = RegexChunking().patterns

    with pytest.raises(UntrustedConfigError, match="patterns"):
        CrawlerRunConfig.load(data, provenance=Provenance.UNTRUSTED)
