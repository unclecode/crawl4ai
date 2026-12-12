import asyncio
import time
import pytest

from crawl4ai import BrowserConfig, CrawlerRunConfig
from crawl4ai.browser_manager import BrowserManager


class _FakePage:
    def __init__(self, label: str):
        self.label = label
        self.closed = False
        self.close_calls = 0

    async def close(self):
        await asyncio.sleep(0)
        self.close_calls += 1
        self.closed = True


class _FakeContext:
    def __init__(self, label: str):
        self.label = label
        self.pages_created = 0
        self.closed = False

    async def new_page(self):
        self.pages_created += 1
        return _FakePage(f"{self.label}-p{self.pages_created}")

    async def close(self):
        await asyncio.sleep(0)
        self.closed = True


def _make_manager(monkeypatch, session_ttl: float = 10.0) -> BrowserManager:
    bm = BrowserManager(BrowserConfig(headless=True, verbose=False))
    bm.session_ttl = session_ttl
    created = []

    async def create_browser_context(cfg=None):
        ctx = _FakeContext(f"ctx{len(created)}")
        created.append(ctx)
        return ctx

    async def noop(*_args, **_kwargs):
        return None

    monkeypatch.setattr(bm, "create_browser_context", create_browser_context)
    monkeypatch.setattr(bm, "setup_context", noop)
    monkeypatch.setattr(bm, "_apply_stealth_to_page", noop)
    monkeypatch.setattr(bm, "_maybe_bump_browser_version", noop)
    return bm


@pytest.mark.asyncio
async def test_reusing_expired_session_closes_old_page_and_returns_fresh_page(monkeypatch):
    bm = _make_manager(monkeypatch, session_ttl=10.0)
    cfg = CrawlerRunConfig(session_id="sess-1")

    page1, ctx1 = await bm.get_page(cfg)
    assert not page1.closed

    # Simulate session TTL expiration
    bm.sessions["sess-1"] = (ctx1, page1, time.time() - 100.0)

    page2, _ctx2 = await bm.get_page(cfg)
    assert page1.closed is True
    assert page1.close_calls == 1
    assert page2 is not page1
    assert page2.closed is False

    # Let any pending event loop callbacks run; fresh page must stay open
    await asyncio.sleep(0)
    assert page2.closed is False


@pytest.mark.asyncio
async def test_reusing_active_session_returns_same_page(monkeypatch):
    bm = _make_manager(monkeypatch, session_ttl=60.0)
    cfg = CrawlerRunConfig(session_id="sess-active")

    page1, _ = await bm.get_page(cfg)
    page2, _ = await bm.get_page(cfg)

    assert page2 is page1
    assert page1.closed is False
    assert page1.close_calls == 0


@pytest.mark.asyncio
async def test_concurrent_get_page_after_ttl_kills_expired_session_once(monkeypatch):
    bm = _make_manager(monkeypatch, session_ttl=10.0)
    cfg_a = CrawlerRunConfig(session_id="sess-expired")
    cfg_b = CrawlerRunConfig(session_id="sess-other")

    expired_page, expired_ctx = await bm.get_page(cfg_a)
    bm.sessions["sess-expired"] = (expired_ctx, expired_page, time.time() - 100.0)

    (page_a, _), (page_b, _) = await asyncio.gather(
        bm.get_page(cfg_a),
        bm.get_page(cfg_b),
    )

    assert expired_page.closed is True
    assert expired_page.close_calls == 1
    assert page_a is not expired_page
    assert page_a.closed is False
    assert page_b.closed is False


@pytest.mark.asyncio
async def test_cleanup_expired_sessions_continues_when_close_raises(monkeypatch):
    bm = _make_manager(monkeypatch, session_ttl=10.0)
    page_a, ctx_a = await bm.get_page(CrawlerRunConfig(session_id="sess-a"))
    page_b, ctx_b = await bm.get_page(CrawlerRunConfig(session_id="sess-b"))

    async def failing_close():
        raise RuntimeError("Target page, context or browser has been closed")

    page_a.close = failing_close
    expired_at = time.time() - 100.0
    bm.sessions["sess-a"] = (ctx_a, page_a, expired_at)
    bm.sessions["sess-b"] = (ctx_b, page_b, expired_at)

    new_page, _ = await bm.get_page(CrawlerRunConfig(session_id="sess-c"))

    assert new_page.closed is False
    assert "sess-a" not in bm.sessions
    assert "sess-b" not in bm.sessions
    assert page_b.closed is True
