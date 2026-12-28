"""MemoryAdaptiveDispatcher re-scores its waiting queue without draining it.

The dispatch loop calls `_update_queue_priorities` on every turn. It used to take
every waiting URL out of the priority queue with an awaited `get()`, score it and
put it back with an awaited `put()`, so a large `arun_many()` spent time
quadratic in the number of URLs there. It now re-scores the heap in place.
These tests pin what must not change: the order in which URLs leave the queue,
the fairness rule, the monitor updates, and that every URL is crawled once.
"""

import asyncio
import random

import pytest

import crawl4ai.async_dispatcher as dispatcher_module
from crawl4ai.async_configs import CrawlerRunConfig
from crawl4ai.async_dispatcher import MemoryAdaptiveDispatcher
from crawl4ai.models import CrawlResult

NOW = 1_000_000.0
FAIRNESS = 600.0


class _Clock:
    """Stands in for the dispatcher module's `time`; moves only when told to."""

    def __init__(self):
        self.now = NOW

    def time(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    fake = _Clock()
    monkeypatch.setattr(dispatcher_module, "time", fake)
    return fake


def _random_items(rng, n, prefix):
    urls = [f"https://example.com/{i}" for i in range(n // 3)]
    items = []
    for i in range(n):
        retry_count = rng.choice([0, 0, 0, 1, 2, 3])
        # Waits below, above and exactly at the fairness timeout.
        wait = rng.choice(
            [rng.uniform(0, FAIRNESS), rng.uniform(0, 2 * FAIRNESS), FAIRNESS]
        )
        # Stored priorities as the dispatcher writes them: a fresh URL, a
        # requeued one, or one already promoted by an earlier pass.
        priority = rng.choice([0, retry_count, -rng.uniform(0, 3 * FAIRNESS)])
        # Repeated URLs: ties are broken by the rest of the tuple (task_id).
        url = rng.choice(urls)
        items.append((priority, (url, f"{prefix}-{i:05d}", retry_count, NOW - wait)))
    return items


def _drain(queue):
    out = []
    while not queue.empty():
        out.append(queue.get_nowait())
    return out


def _drain_score_refill(dispatcher, now):
    """What the dispatcher used to do: take every item out, score it, put it back."""
    rescored = []
    for _, (url, task_id, retry_count, enqueue_time) in _drain(dispatcher.task_queue):
        priority = dispatcher._get_priority_score(now - enqueue_time, retry_count)
        rescored.append((priority, (url, task_id, retry_count, enqueue_time)))
    rescored.sort(key=lambda x: x[0])
    for item in rescored:
        dispatcher.task_queue.put_nowait(item)


@pytest.mark.asyncio
@pytest.mark.parametrize("seed", range(5))
async def test_queue_hands_out_urls_in_the_same_order(clock, seed):
    rng = random.Random(seed)
    reference = MemoryAdaptiveDispatcher(fairness_timeout=FAIRNESS)
    dispatcher = MemoryAdaptiveDispatcher(fairness_timeout=FAIRNESS)
    for item in _random_items(rng, 600, "task"):
        reference.task_queue.put_nowait(item)
        dispatcher.task_queue.put_nowait(item)
    requeued = _random_items(rng, 200, "requeued")

    def push(item):
        reference.task_queue.put_nowait(item)
        dispatcher.task_queue.put_nowait(item)

    # Several passes with time moving on, and pops and pushes in between, as
    # in the dispatch loop.
    expected, actual = [], []
    for _ in range(3):
        _drain_score_refill(reference, clock.now)
        await dispatcher._update_queue_priorities()
        for _ in range(150):
            if requeued and rng.random() < 0.3:
                push(requeued.pop())
            else:
                expected.append(reference.task_queue.get_nowait())
                actual.append(dispatcher.task_queue.get_nowait())
        clock.now += 250.0
    for item in requeued:
        push(item)
    _drain_score_refill(reference, clock.now)
    await dispatcher._update_queue_priorities()
    expected += _drain(reference.task_queue)
    actual += _drain(dispatcher.task_queue)

    assert len(actual) == 800
    assert actual == expected


@pytest.mark.asyncio
async def test_urls_waiting_past_the_fairness_timeout_go_first(clock):
    dispatcher = MemoryAdaptiveDispatcher(fairness_timeout=FAIRNESS)
    for item in [
        (0, ("https://a.example/", "t1", 0, NOW - 5)),
        (2, ("https://b.example/", "t2", 2, NOW - 10)),
        (1, ("https://c.example/", "t3", 1, NOW - 700)),
        (3, ("https://d.example/", "t4", 3, NOW - 900)),
        (1, ("https://e.example/", "t5", 1, NOW - FAIRNESS)),
    ]:
        dispatcher.task_queue.put_nowait(item)

    await dispatcher._update_queue_priorities()

    assert _drain(dispatcher.task_queue) == [
        (-900.0, ("https://d.example/", "t4", 3, NOW - 900)),
        (-700.0, ("https://c.example/", "t3", 1, NOW - 700)),
        (0, ("https://a.example/", "t1", 0, NOW - 5)),
        (1, ("https://e.example/", "t5", 1, NOW - FAIRNESS)),
        (2, ("https://b.example/", "t2", 2, NOW - 10)),
    ]


class _RecordingMonitor:
    def __init__(self, task_ids):
        self.stats = {task_id: {} for task_id in task_ids}
        self.wait_times = {}
        self.queue_statistics = None

    def update_task(self, task_id, wait_time=None, **kwargs):
        self.wait_times[task_id] = wait_time

    def update_queue_statistics(self, **kwargs):
        self.queue_statistics = kwargs


@pytest.mark.asyncio
async def test_monitor_gets_wait_times_and_queue_statistics(clock):
    monitor = _RecordingMonitor(["t1", "t2", "t3"])
    dispatcher = MemoryAdaptiveDispatcher(monitor=monitor)
    for item in [
        (0, ("https://a.example/", "t1", 0, NOW - 30)),
        (0, ("https://b.example/", "t2", 0, NOW - 60)),
        (1, ("https://c.example/", "t3", 1, NOW - 90)),
        (0, ("https://d.example/", "untracked", 0, NOW - 120)),
    ]:
        dispatcher.task_queue.put_nowait(item)

    await dispatcher._update_queue_priorities()

    assert monitor.wait_times == {"t1": 30.0, "t2": 60.0, "t3": 90.0}
    assert monitor.queue_statistics == {
        "total_queued": 4,
        "highest_wait_time": 120.0,
        "avg_wait_time": 75.0,
    }


@pytest.mark.asyncio
async def test_empty_queue_is_left_alone():
    monitor = _RecordingMonitor([])
    dispatcher = MemoryAdaptiveDispatcher(monitor=monitor)

    await dispatcher._update_queue_priorities()

    assert dispatcher.task_queue.empty()
    assert monitor.queue_statistics is None


class _FakeCrawler:
    def __init__(self):
        self.started = []

    async def arun(self, url, config=None, session_id=None):
        self.started.append(url)
        await asyncio.sleep(0)
        return CrawlResult(url=url, html="", success=True)


@pytest.fixture
def normal_memory(monkeypatch):
    monkeypatch.setattr(
        dispatcher_module, "get_true_memory_usage_percent", lambda: 10.0
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_every_url_is_crawled_once(normal_memory, stream):
    urls = [f"https://example.com/page/{i}" for i in range(300)]
    crawler = _FakeCrawler()
    dispatcher = MemoryAdaptiveDispatcher(max_session_permit=4, check_interval=0.01)

    if stream:
        results = [
            r
            async for r in dispatcher.run_urls_stream(urls, crawler, CrawlerRunConfig())
        ]
    else:
        results = await dispatcher.run_urls(urls, crawler, CrawlerRunConfig())

    assert sorted(r.url for r in results) == sorted(urls)
    assert sorted(crawler.started) == sorted(urls)
    assert dispatcher.task_queue.empty()
