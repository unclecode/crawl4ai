"""
Tests for GitHub issue #2509: AsyncUrlSeeder.urls() idled for up to 5 seconds
after the sitemap producer had already finished, because each worker polled
the queue with ``asyncio.wait_for(queue.get(), 5)`` and only noticed
``producer_done`` after the poll timed out.

Fix: workers block on ``_queue_get_or_done`` which wakes on whichever happens
first, a queued URL or the producer finishing. ``urls()`` also discards any
item a blocked producer drops into the queue after every worker has exited on
``max_urls``, so ``queue.join()`` cannot hang.

All tests run without network access: the sitemap producer is stubbed.
"""

import asyncio
import time

import pytest
import pytest_asyncio

from crawl4ai.async_configs import SeedingConfig
from crawl4ai.async_url_seeder import AsyncUrlSeeder, _queue_get_or_done

# The pre-fix code idled ~5s (urls) after the producer finished. Anything well
# below that proves the wake-up; the margin keeps slow CI machines from flaking.
PROMPT = 2.0


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def seeder(tmp_path):
    s = AsyncUrlSeeder(base_directory=tmp_path, cache_root=tmp_path / "cache")
    yield s
    await s.close()


def _stub_sitemap(seeder, n_urls, delay=0.0):
    async def fake_sitemaps(domain, pattern, force=False):
        for i in range(n_urls):
            if delay:
                await asyncio.sleep(delay)
            yield f"https://example.com/page-{i}"

    seeder._from_sitemaps = fake_sitemaps


def _config(**kw):
    base = dict(source="sitemap", extract_head=False, live_check=False,
                concurrency=2, verbose=False, force=True)
    base.update(kw)
    return SeedingConfig(**base)


async def _timed(coro, hard_timeout=20):
    """Run coro, return (result, elapsed). A hang fails the test via timeout."""
    t0 = time.perf_counter()
    result = await asyncio.wait_for(coro, hard_timeout)
    return result, time.perf_counter() - t0


def _capture_queues(monkeypatch):
    """Record every asyncio.Queue created so tests can inspect accounting."""
    created = []
    real_queue = asyncio.Queue

    class RecordingQueue(real_queue):
        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            created.append(self)

    monkeypatch.setattr(asyncio, "Queue", RecordingQueue)
    return created


# ---------------------------------------------------------------------------
# _queue_get_or_done helper
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_helper_returns_queued_item_immediately():
    q, done = asyncio.Queue(), asyncio.Event()
    q.put_nowait("a")
    assert await asyncio.wait_for(_queue_get_or_done(q, done), 1) == "a"


@pytest.mark.asyncio
async def test_helper_returns_none_when_done_and_empty():
    q, done = asyncio.Queue(), asyncio.Event()
    done.set()
    assert await asyncio.wait_for(_queue_get_or_done(q, done), 1) is None


@pytest.mark.asyncio
async def test_helper_drains_items_before_reporting_done():
    """Items queued before producer_done must never be dropped."""
    q, done = asyncio.Queue(), asyncio.Event()
    q.put_nowait("a")
    q.put_nowait("b")
    done.set()
    got = [await asyncio.wait_for(_queue_get_or_done(q, done), 1) for _ in range(3)]
    assert got == ["a", "b", None]


@pytest.mark.asyncio
async def test_helper_wakes_when_producer_finishes_while_waiting():
    q, done = asyncio.Queue(), asyncio.Event()
    waiter = asyncio.create_task(_queue_get_or_done(q, done))
    await asyncio.sleep(0.05)
    assert not waiter.done()  # blocked: nothing queued, producer still running
    t0 = time.perf_counter()
    done.set()
    assert await asyncio.wait_for(waiter, 1) is None
    assert time.perf_counter() - t0 < 0.5


@pytest.mark.asyncio
async def test_helper_wakes_when_item_arrives_while_waiting():
    q, done = asyncio.Queue(), asyncio.Event()
    waiter = asyncio.create_task(_queue_get_or_done(q, done))
    await asyncio.sleep(0.05)
    q.put_nowait("late")
    assert await asyncio.wait_for(waiter, 1) == "late"
    assert q.empty()


@pytest.mark.asyncio
async def test_helper_item_and_done_together_loses_nothing():
    """put + set in the same tick: the item must come out, then None."""
    q, done = asyncio.Queue(), asyncio.Event()
    waiter = asyncio.create_task(_queue_get_or_done(q, done))
    await asyncio.sleep(0.05)
    q.put_nowait("x")
    done.set()
    first = await asyncio.wait_for(waiter, 1)
    second = await asyncio.wait_for(_queue_get_or_done(q, done), 1)
    assert (first, second) == ("x", None)


@pytest.mark.asyncio
async def test_helper_many_waiters_each_item_delivered_exactly_once():
    q, done = asyncio.Queue(), asyncio.Event()
    waiters = [asyncio.create_task(_queue_get_or_done(q, done)) for _ in range(5)]
    await asyncio.sleep(0.05)
    for i in range(3):
        q.put_nowait(i)
    await asyncio.sleep(0.05)
    done.set()
    results = await asyncio.wait_for(asyncio.gather(*waiters), 2)
    assert sorted(r for r in results if r is not None) == [0, 1, 2]
    assert results.count(None) == 2
    assert q.empty()


@pytest.mark.asyncio
async def test_helper_cancellation_leaves_no_stray_tasks_and_no_lost_items():
    q, done = asyncio.Queue(), asyncio.Event()
    before = {t for t in asyncio.all_tasks()}
    waiter = asyncio.create_task(_queue_get_or_done(q, done))
    await asyncio.sleep(0.05)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    await asyncio.sleep(0)
    leftover = {t for t in asyncio.all_tasks() if not t.done()} - before
    leftover.discard(asyncio.current_task())
    assert not leftover, f"stray tasks after cancel: {leftover}"
    # The queue must still be fully usable: no orphaned getter swallows an item.
    q.put_nowait("after")
    assert await asyncio.wait_for(_queue_get_or_done(q, done), 1) == "after"


# ---------------------------------------------------------------------------
# urls(): wake on producer finish
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_urls_returns_promptly_after_producer_finishes(seeder):
    _stub_sitemap(seeder, 3)
    res, elapsed = await _timed(seeder.urls("example.com", _config()))
    assert sorted(r["url"] for r in res) == [
        f"https://example.com/page-{i}" for i in range(3)]
    assert elapsed < PROMPT, f"urls() idled {elapsed:.2f}s after producer finished"


@pytest.mark.asyncio
async def test_urls_empty_queue_at_producer_finish(seeder):
    """Producer yields nothing: every worker is parked on an empty queue."""
    _stub_sitemap(seeder, 0)
    res, elapsed = await _timed(seeder.urls("example.com", _config(concurrency=10)))
    assert res == []
    assert elapsed < PROMPT


@pytest.mark.asyncio
async def test_urls_slow_producer_workers_idle_then_wake(seeder):
    """Workers drain the queue and park while the producer is slow; the
    producer finishing must still wake them without a poll delay."""
    _stub_sitemap(seeder, 4, delay=0.1)
    res, elapsed = await _timed(seeder.urls("example.com", _config(concurrency=3)))
    assert len(res) == 4
    assert elapsed < PROMPT


@pytest.mark.asyncio
async def test_urls_more_workers_than_urls(seeder):
    _stub_sitemap(seeder, 2)
    res, elapsed = await _timed(seeder.urls("example.com", _config(concurrency=25)))
    assert len(res) == 2
    assert elapsed < PROMPT


# ---------------------------------------------------------------------------
# urls(): max_urls early stop, flush and queue.join
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_urls_max_urls_early_stop_returns_promptly(seeder):
    _stub_sitemap(seeder, 10)
    res, elapsed = await _timed(
        seeder.urls("example.com", _config(concurrency=5, max_urls=3)))
    assert len(res) == 3
    assert elapsed < PROMPT


@pytest.mark.asyncio
async def test_urls_max_urls_queue_accounting_balanced(seeder, monkeypatch):
    """Every put gets exactly one task_done, even after the max_urls flush."""
    created = _capture_queues(monkeypatch)
    _stub_sitemap(seeder, 200)
    res, _ = await _timed(
        seeder.urls("example.com", _config(concurrency=4, max_urls=5)))
    assert len(res) == 5
    assert len(created) == 1
    q = created[0]
    assert q.empty()
    assert q._unfinished_tasks == 0


@pytest.mark.asyncio
async def test_urls_queue_accounting_balanced_without_max_urls(seeder, monkeypatch):
    created = _capture_queues(monkeypatch)
    _stub_sitemap(seeder, 50)
    res, elapsed = await _timed(seeder.urls("example.com", _config(concurrency=3)))
    assert len(res) == 50
    assert elapsed < PROMPT
    assert created[0]._unfinished_tasks == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("concurrency,max_urls", [(1, 1), (1, 3), (2, 1)])
async def test_urls_max_urls_with_full_queue_does_not_hang(
        seeder, monkeypatch, concurrency, max_urls):
    """Regression: with the queue full when max_urls is hit, the flush
    unblocked the producer, whose last put() landed after every worker had
    exited. queue.join() then waited forever (pre-existing, also on develop)."""
    created = _capture_queues(monkeypatch)
    _stub_sitemap(seeder, 20000)  # far more than the 1000-slot queue
    res, elapsed = await _timed(
        seeder.urls("example.com", _config(concurrency=concurrency, max_urls=max_urls)),
        hard_timeout=15)
    assert len(res) == max_urls
    assert elapsed < PROMPT
    assert created[0]._unfinished_tasks == 0


@pytest.mark.asyncio
async def test_urls_cancelled_midway_leaves_no_stray_tasks(seeder):
    """Cancelling the whole call must not leak worker/producer/helper tasks."""
    release = asyncio.Event()

    async def hanging_sitemaps(domain, pattern, force=False):
        yield "https://example.com/one"
        await release.wait()  # producer never finishes on its own
        yield "https://example.com/two"

    seeder._from_sitemaps = hanging_sitemaps
    before = set(asyncio.all_tasks())
    call = asyncio.create_task(seeder.urls("example.com", _config(concurrency=3)))
    await asyncio.sleep(0.2)  # workers parked, producer parked
    call.cancel()
    with pytest.raises(asyncio.CancelledError):
        await call
    # urls() gathers children but cancelling the parent cancels the gather's
    # children; give the loop a few ticks to settle.
    for _ in range(5):
        await asyncio.sleep(0.05)
    leftover = {t for t in asyncio.all_tasks() if not t.done()} - before
    leftover.discard(asyncio.current_task())
    assert not leftover, f"leaked tasks after cancel: {leftover}"


# ---------------------------------------------------------------------------
# extract_head_for_urls()
# ---------------------------------------------------------------------------

def _stub_validate(seeder, delay=0.0, fail_on=None):
    async def fake_validate(url, res_list, **kwargs):
        if delay:
            await asyncio.sleep(delay)
        if fail_on and url == fail_on:
            raise RuntimeError("boom")
        res_list.append({"url": url, "status": "valid", "head_data": {}})

    seeder._validate = fake_validate


@pytest.mark.asyncio
async def test_extract_head_for_urls_completes_promptly(seeder):
    _stub_validate(seeder)
    urls = [f"https://example.com/p{i}" for i in range(5)]
    res, elapsed = await _timed(
        seeder.extract_head_for_urls(urls, concurrency=3))
    assert sorted(r["url"] for r in res) == sorted(urls)
    assert elapsed < PROMPT


@pytest.mark.asyncio
async def test_extract_head_for_urls_empty_list(seeder):
    _stub_validate(seeder)
    res, elapsed = await _timed(seeder.extract_head_for_urls([], concurrency=4))
    assert res == []
    assert elapsed < PROMPT


@pytest.mark.asyncio
async def test_extract_head_for_urls_join_then_cancel_leaves_no_tasks(
        seeder, monkeypatch):
    """join() completes, workers are cancelled and awaited, nothing leaks, and
    every put got exactly one task_done (including a failing URL)."""
    created = _capture_queues(monkeypatch)
    _stub_validate(seeder, delay=0.02, fail_on="https://example.com/p2")
    urls = [f"https://example.com/p{i}" for i in range(6)]
    before = set(asyncio.all_tasks())
    res, elapsed = await _timed(
        seeder.extract_head_for_urls(urls, concurrency=3))
    assert elapsed < PROMPT
    by_url = {r["url"]: r for r in res}
    assert set(by_url) == set(urls)
    assert by_url["https://example.com/p2"]["status"] == "failed"
    assert created[0]._unfinished_tasks == 0
    await asyncio.sleep(0)
    leftover = {t for t in asyncio.all_tasks() if not t.done()} - before
    leftover.discard(asyncio.current_task())
    assert not leftover, f"leaked tasks: {leftover}"


@pytest.mark.asyncio
async def test_extract_head_for_urls_duplicates_are_skipped(seeder, monkeypatch):
    created = _capture_queues(monkeypatch)
    _stub_validate(seeder)
    urls = ["https://example.com/a", "https://example.com/a",
            "https://example.com/b"]
    res, elapsed = await _timed(seeder.extract_head_for_urls(urls, concurrency=2))
    assert sorted(r["url"] for r in res) == [
        "https://example.com/a", "https://example.com/b"]
    assert created[0]._unfinished_tasks == 0
    assert elapsed < PROMPT
