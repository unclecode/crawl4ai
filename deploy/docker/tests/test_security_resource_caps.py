"""
R5 resource-governance tests: request body-size limit (413) and the
defense-in-depth deep-crawl clamp. (The client-driven unbounded-crawl critical
is closed upstream by R2 forbidding deep_crawl_strategy on untrusted bodies.)
"""

import pytest

pytestmark = pytest.mark.posture


class TestBodySizeLimit:
    def test_oversize_content_length_413(self, stock_client, server_module):
        from auth import create_access_token
        h = {
            "Authorization": f"Bearer {create_access_token({'sub': 'u@x.com'})}",
            "Content-Length": str(50 * 1024 * 1024),  # 50 MiB, over the 10 MiB cap
            "Content-Type": "application/json",
        }
        # TestClient won't actually send 50MiB; the declared Content-Length is
        # what the middleware checks.
        r = stock_client.post("/crawl", data=b"{}", headers=h)
        assert r.status_code == 413, r.status_code

    def test_normal_body_not_blocked_by_size(self, stock_client, server_module):
        from auth import create_access_token
        h = {"Authorization": f"Bearer {create_access_token({'sub': 'u@x.com'})}"}
        # Small body: must pass the size gate (then rejected for missing urls, etc).
        r = stock_client.post("/crawl", json={}, headers=h)
        assert r.status_code != 413


    def test_oversize_chunked_body_413(self, stock_client, server_module):
        # Report 2026-11 (docker-chunked-body-limit): a chunked body has no
        # Content-Length, and the middleware only checked that header.
        from auth import create_access_token
        h = {"Authorization": f"Bearer {create_access_token({'sub': 'u@x.com'})}",
             "Content-Type": "application/json"}

        def body():
            yield b'{"urls":["https://example.com"],"pad":"'
            for _ in range(11):
                yield b"a" * (1024 * 1024)
            yield b'"}'

        r = stock_client.post("/crawl", content=body(), headers=h)
        assert r.status_code == 413, r.status_code


def _run_limited(max_bytes, chunks, headers=()):
    """Drive BodySizeLimitMiddleware with a body sent as `chunks`.
    Returns (status, bytes the app read)."""
    import asyncio
    from governor import BodySizeLimitMiddleware

    read = []

    async def app(scope, receive, send):
        while True:
            m = await receive()
            if m["type"] == "http.disconnect":
                return
            read.append(m.get("body", b""))
            if not m.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    msgs = [{"type": "http.request", "body": c, "more_body": i < len(chunks) - 1}
            for i, c in enumerate(chunks)]
    sent = []

    async def receive():
        return msgs.pop(0)

    async def send(m):
        sent.append(m)

    scope = {"type": "http", "headers": [(k.encode(), v.encode()) for k, v in headers]}
    asyncio.run(BodySizeLimitMiddleware(app, max_bytes=max_bytes)(scope, receive, send))
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    return status, sum(map(len, read))


class TestBodySizeLimitCountsBytes:
    def test_body_at_the_limit_passes(self):
        assert _run_limited(10, [b"12345", b"67890"]) == (200, 10)

    def test_unknown_length_over_the_limit_413(self):
        status, read = _run_limited(10, [b"12345", b"67890", b"1"])
        assert status == 413 and read <= 10

    def test_many_small_chunks_413(self):
        status, read = _run_limited(10, [b"x"] * 50)
        assert status == 413 and read <= 10

    def test_declared_length_that_lies_413(self):
        status, _ = _run_limited(10, [b"x" * 16], headers=[("content-length", "4")])
        assert status == 413

    def test_declared_oversize_rejected_before_reading(self):
        assert _run_limited(10, [b"x" * 16], headers=[("content-length", "16")]) == (413, 0)

class TestDeepCrawlClamp:
    def test_infinite_max_pages_clamped(self):
        from governor import clamp_deep_crawl, DEFAULT_MAX_PAGES
        from crawl4ai.deep_crawling import BFSDeepCrawlStrategy
        from crawl4ai import CrawlerRunConfig

        strat = BFSDeepCrawlStrategy(max_depth=99)  # max_pages defaults to infinity
        cfg = CrawlerRunConfig(deep_crawl_strategy=strat)
        clamp_deep_crawl(cfg)
        assert cfg.deep_crawl_strategy.max_pages <= DEFAULT_MAX_PAGES
        assert cfg.deep_crawl_strategy.max_depth <= 5

    def test_no_deep_crawl_is_noop(self):
        from governor import clamp_deep_crawl
        from crawl4ai import CrawlerRunConfig
        cfg = CrawlerRunConfig()
        clamp_deep_crawl(cfg)  # must not raise
        assert cfg.deep_crawl_strategy is None

    def test_nan_limits_clamped(self):
        from governor import clamp_deep_crawl
        from crawl4ai.deep_crawling import BFSDeepCrawlStrategy
        from crawl4ai import CrawlerRunConfig
        nan = float("nan")
        cfg = CrawlerRunConfig(deep_crawl_strategy=BFSDeepCrawlStrategy(max_depth=nan, max_pages=nan))
        clamp_deep_crawl(cfg)
        assert (cfg.deep_crawl_strategy.max_pages, cfg.deep_crawl_strategy.max_depth) == (100, 5)

    def test_url_length_guard_added_even_without_filter_chain(self):
        from governor import URLLengthFilter, clamp_deep_crawl
        from crawl4ai.deep_crawling import BFSDeepCrawlStrategy
        from crawl4ai import CrawlerRunConfig
        cfg = CrawlerRunConfig(deep_crawl_strategy=BFSDeepCrawlStrategy(max_depth=1, filter_chain=None))
        clamp_deep_crawl(cfg)
        guard = cfg.deep_crawl_strategy.filter_chain.filters[0]
        assert isinstance(guard, URLLengthFilter)
        assert not guard.apply("https://a.com/" + "x" * 3000)
        assert guard.apply("https://a.com/blog/post")

    def test_zero_max_pages_means_no_limit(self):
        from governor import clamp_deep_crawl
        from crawl4ai.deep_crawling import BFSDeepCrawlStrategy
        from crawl4ai import CrawlerRunConfig
        cfg = CrawlerRunConfig(deep_crawl_strategy=BFSDeepCrawlStrategy(max_depth=2))
        clamp_deep_crawl(cfg, max_pages=0)
        assert cfg.deep_crawl_strategy.max_pages == float("inf")


class TestUntrustedDeepCrawlStillForbidden:
    def test_request_cannot_set_deep_crawl(self):
        # The clamp is defense in depth; the primary control is R2 rejecting it.
        from crawl4ai.async_configs import CrawlerRunConfig, Provenance, UntrustedConfigError
        with pytest.raises(UntrustedConfigError):
            CrawlerRunConfig.load(
                {"deep_crawl_strategy": {"type": "BFSDeepCrawlStrategy", "params": {"max_depth": 9}}},
                provenance=Provenance.UNTRUSTED,
            )


class TestConfigCaps:
    def test_job_queue_caps_defaults(self):
        from governor import job_queue_caps
        caps = job_queue_caps({})
        assert caps == {"maxsize": 1000, "workers": 4, "per_principal": 0}

    def test_zero_means_unbounded(self):
        from governor import job_queue_caps, wall_clock_seconds
        caps = job_queue_caps({"limits": {"queue": {"maxsize": 0, "per_principal": 0}}})
        assert caps["maxsize"] == 0 and caps["per_principal"] == 0
        assert wall_clock_seconds({}) == 0  # no deadline by default

    def test_wall_clock_configurable(self):
        from governor import wall_clock_seconds
        assert wall_clock_seconds({"limits": {"wall_clock_s": 30}}) == 30


@pytest.mark.asyncio
class TestWorkQueue:
    async def test_queue_full_without_drain(self):
        import asyncio
        from work_queue import WorkQueue, QueueFull
        q = WorkQueue(maxsize=1, workers=1)
        q._q = asyncio.Queue(maxsize=1)  # bypass workers so nothing drains

        async def noop():
            pass
        q.submit(noop)
        with pytest.raises(QueueFull):
            q.submit(noop)

    async def test_unbounded_never_full(self):
        import asyncio
        from work_queue import WorkQueue
        q = WorkQueue(maxsize=0, workers=1)
        q._q = asyncio.Queue(maxsize=0)

        async def noop():
            pass
        for _ in range(200):
            q.submit(noop)  # maxsize 0 => unbounded, never raises

    async def test_per_principal_quota(self):
        import asyncio
        from work_queue import WorkQueue, QuotaExceeded
        q = WorkQueue(maxsize=0, workers=1, per_principal=1)
        q._q = asyncio.Queue(maxsize=0)

        async def noop():
            pass
        q.submit(noop, principal="alice")
        with pytest.raises(QuotaExceeded):
            q.submit(noop, principal="alice")
        q.submit(noop, principal="bob")  # different caller is fine

    async def test_runs_job_and_releases_counter(self):
        import asyncio
        from work_queue import WorkQueue
        q = WorkQueue(maxsize=10, workers=1, per_principal=5)
        await q.start()
        try:
            done = asyncio.Event()

            async def job():
                done.set()
            q.submit(job, principal="p")
            await asyncio.wait_for(done.wait(), timeout=2)
            await asyncio.sleep(0.05)  # allow the finally/release to run
            assert q._counts.get("p", 0) == 0
        finally:
            await q.stop()

    async def test_stop_cancels_inflight_job_cleanly_and_resets_quota(self):
        import asyncio
        from work_queue import WorkQueue

        loop = asyncio.get_running_loop()
        unhandled = []
        prev_handler = loop.get_exception_handler()
        loop.set_exception_handler(lambda _loop, ctx: unhandled.append(ctx))

        q = WorkQueue(maxsize=10, workers=1, per_principal=2)
        started = asyncio.Event()
        release = asyncio.Event()
        job_cancelled = False

        async def blocking_job():
            nonlocal job_cancelled
            started.set()
            try:
                await release.wait()
            except asyncio.CancelledError:
                job_cancelled = True
                raise

        async def queued_job():
            pass

        try:
            await q.start()
            q.submit(blocking_job, principal="alice")
            q.submit(queued_job, principal="alice")
            await asyncio.wait_for(started.wait(), timeout=2)

            await q.stop()

            assert job_cancelled is True
            assert q._counts == {}
            await asyncio.sleep(0)
            assert unhandled == [], f"unexpected worker task errors on stop: {unhandled}"

            await q.start()
            done = asyncio.Event()

            async def after_restart():
                done.set()

            q.submit(after_restart, principal="alice")
            await asyncio.wait_for(done.wait(), timeout=2)
        finally:
            release.set()
            await q.stop()
            loop.set_exception_handler(prev_handler)


class TestEnqueueMapping:
    def test_enqueue_maps_queue_full_to_503(self):
        import asyncio
        import api
        import work_queue
        from fastapi import HTTPException
        q = work_queue.WorkQueue(maxsize=1, workers=1)
        q._q = asyncio.Queue(maxsize=1)
        work_queue.set_job_queue(q)

        async def noop():
            pass
        try:
            api._enqueue_job(None, noop)  # fills the queue
            with pytest.raises(HTTPException) as exc:
                api._enqueue_job(None, noop)
            assert exc.value.status_code == 503
            assert exc.value.headers.get("Retry-After")
        finally:
            work_queue.set_job_queue(None)

    def test_enqueue_maps_quota_to_429(self):
        import asyncio
        import api
        import work_queue
        from fastapi import HTTPException
        q = work_queue.WorkQueue(maxsize=0, workers=1, per_principal=1)
        q._q = asyncio.Queue(maxsize=0)
        work_queue.set_job_queue(q)

        async def noop():
            pass
        try:
            api._enqueue_job(None, noop, principal="a")
            with pytest.raises(HTTPException) as exc:
                api._enqueue_job(None, noop, principal="a")
            assert exc.value.status_code == 429
        finally:
            work_queue.set_job_queue(None)
