"""RoundRobinProxyStrategy survives CrawlerRunConfig.dump()/load() and empty pools."""

import json

import pytest

from crawl4ai import CrawlerRunConfig, ProxyConfig, RoundRobinProxyStrategy
from crawl4ai.async_configs import (
    Provenance,
    UntrustedConfigError,
    from_serializable_dict,
)


def _roundtrip(
    strategy: RoundRobinProxyStrategy, provenance: Provenance = Provenance.TRUSTED
):
    wire = json.loads(
        json.dumps(CrawlerRunConfig(proxy_rotation_strategy=strategy).dump())
    )
    return CrawlerRunConfig.load(wire, provenance=provenance).proxy_rotation_strategy


@pytest.mark.asyncio
async def test_proxies_survive_dump_load():
    proxies = [
        ProxyConfig(
            server="http://proxy1.test:8080",
            username="alice",
            password="secret",
        ),
        ProxyConfig(server="http://proxy2.test:8081", ip="198.51.100.2"),
    ]
    loaded = _roundtrip(RoundRobinProxyStrategy(proxies))

    assert isinstance(loaded, RoundRobinProxyStrategy)
    first = await loaded.get_next_proxy()
    second = await loaded.get_next_proxy()
    third = await loaded.get_next_proxy()

    assert first.to_dict() == proxies[0].to_dict()
    assert second.to_dict() == proxies[1].to_dict()
    assert third.to_dict() == proxies[0].to_dict()


@pytest.mark.asyncio
async def test_proxies_added_via_add_proxies_and_iterators_survive_dump_load():
    strategy = RoundRobinProxyStrategy(
        iter([ProxyConfig(server="http://proxy1.test:8080")])
    )
    strategy.add_proxies([ProxyConfig(server="http://proxy2.test:8081")])

    loaded = _roundtrip(strategy)
    servers = [
        (await loaded.get_next_proxy()).server,
        (await loaded.get_next_proxy()).server,
    ]
    assert servers == ["http://proxy1.test:8080", "http://proxy2.test:8081"]


def test_proxies_property_returns_defensive_copy():
    strategy = RoundRobinProxyStrategy([ProxyConfig(server="http://proxy1.test:8080")])
    exposed = strategy.proxies
    exposed.clear()

    assert len(strategy.proxies) == 1


def test_empty_strategy_dumps_no_params():
    dumped = CrawlerRunConfig(proxy_rotation_strategy=RoundRobinProxyStrategy()).dump()

    assert dumped["params"]["proxy_rotation_strategy"] == {
        "type": "RoundRobinProxyStrategy",
        "params": {},
    }


@pytest.mark.asyncio
async def test_empty_add_proxies_and_empty_iterator_return_none():
    from_add = RoundRobinProxyStrategy()
    from_add.add_proxies([])
    assert await from_add.get_next_proxy() is None
    assert await from_add.get_proxy_for_session("s1") is None

    from_iter = RoundRobinProxyStrategy(iter([]))
    assert await from_iter.get_next_proxy() is None


def test_untrusted_provenance_still_rejects_proxy_rotation_strategy():
    strategy = RoundRobinProxyStrategy([ProxyConfig(server="http://proxy1.test:8080")])
    with pytest.raises(UntrustedConfigError):
        _roundtrip(strategy, provenance=Provenance.UNTRUSTED)

    with pytest.raises(UntrustedConfigError):
        from_serializable_dict(
            {"type": "RoundRobinProxyStrategy", "params": {}},
            provenance=Provenance.UNTRUSTED,
        )
