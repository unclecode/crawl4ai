"""#2423: egress DNS must not run on the server's event loop.

https://github.com/unclecode/crawl4ai/issues/2423

The pinning proxy resolves every Chromium connection (resolve_and_pin ->
getaddrinfo, which blocks), and both crawl handlers resolve every seed
(_normalize_and_validate_seeds -> validate_url_destination). Run on the event
loop, each lookup freezes the whole server. They must run in a worker thread,
and in a small dedicated pool, not the loop's default executor, which the
crawler shares for scraping, LLM extraction and PDF work.

The stubs below never block when they find themselves on the event loop (they
record it and return), so a regression fails fast instead of hanging the test.
"""

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
import pytest_asyncio

import egress_broker
import egress_proxy
from egress_broker import EgressBlocked
from egress_proxy import PinningProxy

_PROXY_ENV = (
    "CRAWL4AI_UPSTREAM_PROXY",
    "HTTP_PROXY",
    "http_proxy",
    "HTTPS_PROXY",
    "https_proxy",
    "NO_PROXY",
    "no_proxy",
)
CONNECT = b"CONNECT slow.example:443 HTTP/1.1\r\n\r\n"
ABSOLUTE = b"GET http://slow.example/ HTTP/1.1\r\nHost: slow.example\r\n\r\n"
# The tests patch asyncio.open_connection (the name the proxy dials with);
# the test client keeps the real one.
_REAL_OPEN = asyncio.open_connection


@pytest.fixture(autouse=True)
def _clear_proxy_env(monkeypatch):
    for name in _PROXY_ENV:
        monkeypatch.delenv(name, raising=False)


def _on_loop() -> bool:
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


async def _wait_until(pred, timeout=3.0):
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while not pred():
        if loop.time() > end:
            return False
        await asyncio.sleep(0.01)
    return True


async def _status(proxy, line, timeout=5.0):
    """Send one request line to the proxy; return its first reply line (b"" = closed)."""
    r, w = await _REAL_OPEN(proxy.bound_host, proxy.bound_port)
    try:
        w.write(line)
        await w.drain()
        return await asyncio.wait_for(r.readline(), timeout)
    finally:
        w.close()


@pytest_asyncio.fixture
async def proxy():
    p = PinningProxy()
    await p.start()
    try:
        yield p
    finally:
        await p.stop()


class _Spy:
    """Stub for egress_proxy.resolve_and_pin: records where it ran, then refuses."""

    def __init__(self):
        self.on_loop = []
        self.threads = []

    def __call__(self, url):
        self.on_loop.append(_on_loop())
        self.threads.append(threading.current_thread().name)
        raise EgressBlocked()


# ─────────────────────────── proxy: off the loop ───────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize("line", [CONNECT, ABSOLUTE], ids=["connect", "absolute-form"])
async def test_proxy_lookup_runs_off_the_event_loop(monkeypatch, proxy, line):
    spy = _Spy()
    monkeypatch.setattr(egress_proxy, "resolve_and_pin", spy)
    assert b"403" in await _status(proxy, line)
    assert spy.on_loop == [False]


@pytest.mark.asyncio
async def test_proxy_lookup_uses_the_dedicated_dns_pool(monkeypatch, proxy):
    spy = _Spy()
    monkeypatch.setattr(egress_proxy, "resolve_and_pin", spy)
    await _status(proxy, CONNECT)
    assert spy.threads and all(
        t.startswith("egress-dns") for t in spy.threads
    ), spy.threads


# ───────────── proxy: not coupled to the loop's default executor (ask 1) ─────────────


@pytest.mark.asyncio
async def test_connect_resolves_while_the_default_executor_is_busy(monkeypatch, proxy):
    # Scraping, LLM extraction and PDF work use the default executor. A busy
    # default executor must not hold up a browser connection.
    loop = asyncio.get_running_loop()
    busy = ThreadPoolExecutor(max_workers=1)
    loop.set_default_executor(busy)
    gate = threading.Event()
    hog = loop.run_in_executor(None, gate.wait, 10)
    monkeypatch.setattr(egress_proxy, "resolve_and_pin", _Spy())
    try:
        assert b"403" in await _status(proxy, CONNECT, timeout=3)
    finally:
        gate.set()
        await hog


@pytest.mark.asyncio
async def test_default_executor_runs_while_dns_lookups_hang(monkeypatch, proxy):
    # The reverse: hung lookups (a slow authoritative DNS server) must not
    # starve the default executor's work.
    loop = asyncio.get_running_loop()
    loop.set_default_executor(ThreadPoolExecutor(max_workers=2))
    release = threading.Event()
    started, finished = [], []

    def hung(url):
        if _on_loop():
            finished.append(url)
            raise EgressBlocked()
        started.append(url)
        release.wait(5)
        finished.append(url)
        raise EgressBlocked()

    monkeypatch.setattr(egress_proxy, "resolve_and_pin", hung)
    conns = [
        asyncio.ensure_future(_status(proxy, CONNECT, timeout=8)) for _ in range(2)
    ]
    try:
        await _wait_until(lambda: len(started) == 2 or finished)
        assert await asyncio.wait_for(asyncio.to_thread(lambda: 42), 3) == 42
        assert finished == []  # the work ran while both lookups were still hung
    finally:
        release.set()
        await asyncio.gather(*conns, return_exceptions=True)


@pytest.mark.asyncio
async def test_dns_pool_is_bounded(monkeypatch, proxy):
    size = egress_broker.DNS_POOL_SIZE
    release, lock = threading.Event(), threading.Lock()
    state = {"running": 0, "peak": 0, "started": 0}

    def hung(url):
        if _on_loop():
            raise EgressBlocked()
        with lock:
            state["running"] += 1
            state["started"] += 1
            state["peak"] = max(state["peak"], state["running"])
        release.wait(5)
        with lock:
            state["running"] -= 1
        raise EgressBlocked()

    monkeypatch.setattr(egress_proxy, "resolve_and_pin", hung)
    conns = [
        asyncio.ensure_future(_status(proxy, CONNECT, timeout=8))
        for _ in range(size + 3)
    ]
    try:
        assert await _wait_until(lambda: state["started"] >= size)
        await asyncio.sleep(0.2)  # room for any lookup beyond the bound to start
        assert state["peak"] == size
    finally:
        release.set()
        statuses = await asyncio.gather(*conns, return_exceptions=True)
    assert all(isinstance(s, bytes) and b"403" in s for s in statuses), statuses


# ─────────────────────────── proxy: still fail-closed ───────────────────────────


class _NoDial:
    """Spy for egress_proxy.asyncio.open_connection: records and refuses every dial."""

    def __init__(self):
        self.dialed = []

    async def __call__(self, host, port, *a, **k):
        self.dialed.append((host, port))
        raise ConnectionRefusedError()


@pytest.mark.asyncio
async def test_unexpected_resolver_error_fails_closed(monkeypatch, proxy):
    def boom(url):
        raise RuntimeError("resolver crashed")

    no_dial = _NoDial()
    monkeypatch.setattr(egress_proxy, "resolve_and_pin", boom)
    monkeypatch.setattr(egress_proxy.asyncio, "open_connection", no_dial)
    r, w = await _REAL_OPEN(proxy.bound_host, proxy.bound_port)
    w.write(CONNECT)
    await w.drain()
    reply = await asyncio.wait_for(r.read(), 5)
    w.close()
    assert b"200" not in reply and no_dial.dialed == []


@pytest.mark.asyncio
async def test_dead_dns_pool_fails_closed(monkeypatch, proxy):
    dead = ThreadPoolExecutor(max_workers=1)
    dead.shutdown()
    monkeypatch.setattr(egress_proxy, "DNS_POOL", dead)
    no_dial = _NoDial()
    monkeypatch.setattr(egress_proxy.asyncio, "open_connection", no_dial)
    r, w = await _REAL_OPEN(proxy.bound_host, proxy.bound_port)
    w.write(CONNECT)
    await w.drain()
    reply = await asyncio.wait_for(r.read(), 5)
    w.close()
    assert b"200" not in reply and no_dial.dialed == []


# Controls: the real resolve_and_pin, offline DNS. Same answers as before.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "ip", ["169.254.169.254", "127.0.0.1", "10.0.0.1", "::1", "::ffff:127.0.0.1"]
)
async def test_internal_target_still_refused(monkeypatch, offline_dns, proxy, ip):
    offline_dns.set("evil.example", ip)
    no_dial = _NoDial()
    monkeypatch.setattr(egress_proxy.asyncio, "open_connection", no_dial)
    assert b"403" in await _status(proxy, b"CONNECT evil.example:443 HTTP/1.1\r\n\r\n")
    assert no_dial.dialed == []


@pytest.mark.asyncio
async def test_rebinding_host_resolved_once_and_pinned(
    monkeypatch, rebinding_dns, proxy
):
    resolver = rebinding_dns("rebind.example", "93.184.216.34", "169.254.169.254")
    no_dial = _NoDial()
    monkeypatch.setattr(egress_proxy.asyncio, "open_connection", no_dial)
    await _status(proxy, b"CONNECT rebind.example:443 HTTP/1.1\r\n\r\n")
    assert no_dial.dialed == [("93.184.216.34", 443)]
    assert resolver.calls == 1


# ─────────────────── api.py: the seed check (ask 2, runtime) ───────────────────

GOOD = "https://example.com/"


@pytest.fixture
def seed_spy(monkeypatch):
    """Fake crawler + a validate_url_destination stub that records where it ran."""
    import api
    import crawler_pool
    from crawl4ai import CrawlResult

    spy = _Spy()

    def validate(url):
        spy.on_loop.append(_on_loop())
        spy.threads.append(threading.current_thread().name)

    class FakeCrawler:
        async def arun(self, url, **kwargs):
            return CrawlResult(url=url, html="ok", success=True)

        async def arun_many(self, urls, config=None, **kwargs):
            results = [CrawlResult(url=u, html="ok", success=True) for u in urls]
            if not config.stream:
                return results

            async def gen():
                for r in results:
                    yield r

            return gen()

    async def get_crawler(*args, **kwargs):
        return FakeCrawler()

    async def release_crawler(*args, **kwargs):
        return None

    monkeypatch.setattr(api, "validate_url_destination", validate)
    monkeypatch.setattr(crawler_pool, "get_crawler", get_crawler)
    monkeypatch.setattr(crawler_pool, "release_crawler", release_crawler)
    return spy


def _auth():
    from auth import create_access_token

    return {"Authorization": f"Bearer {create_access_token({'sub': 'u@x.com'})}"}


@pytest.mark.parametrize("path", ["/crawl", "/crawl/stream"])
def test_seed_check_runs_off_the_event_loop(stock_client, seed_spy, path):
    r = stock_client.post(path, json={"urls": [GOOD, GOOD]}, headers=_auth())
    assert r.status_code == 200, r.text
    assert seed_spy.on_loop == [False, False]


@pytest.mark.parametrize("path", ["/crawl", "/crawl/stream"])
def test_seed_check_uses_the_dedicated_dns_pool(stock_client, seed_spy, path):
    r = stock_client.post(path, json={"urls": [GOOD]}, headers=_auth())
    assert r.status_code == 200, r.text
    assert seed_spy.threads and all(
        t.startswith("egress-dns") for t in seed_spy.threads
    ), seed_spy.threads
