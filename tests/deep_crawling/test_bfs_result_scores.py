import json

import pytest

from crawl4ai import CrawlerRunConfig
from crawl4ai.deep_crawling import BFSDeepCrawlStrategy
from crawl4ai.deep_crawling.scorers import URLScorer
from crawl4ai.models import CrawlResult

ROOT = "https://example.com/"
ZERO = ROOT + "zero"
FAILED = ROOT + "failed"
HIGH = ROOT + "high"
REDIRECT = ROOT + "destination"
SCORES = {ZERO: 0.0, FAILED: -0.5, HIGH: 0.8}


class RecordingScorer(URLScorer):
    def __init__(self, scores):
        super().__init__()
        self.calls = []
        self.scores = scores

    def _calculate_score(self, url):
        self.calls.append(url)
        return self.scores[url]


class FixtureCrawler:
    def __init__(self):
        self.requested = []

    async def arun_many(self, urls, config):
        self.requested.extend(urls)
        results = [
            CrawlResult(
                url=url,
                redirected_url=REDIRECT if url in (ZERO, HIGH) else None,
                success=url != FAILED,
                html="",
                links={
                    "internal": (
                        [{"href": child} for child in SCORES] if url == ROOT else []
                    )
                },
                metadata={"retained": url},
            )
            for url in reversed(urls)
        ]
        if not config.stream:
            return results

        async def stream():
            for result in results:
                yield result

        return stream()


async def run(strategy, stream, crawler=None):
    crawler = crawler or FixtureCrawler()
    response = await strategy.arun(ROOT, crawler, CrawlerRunConfig(stream=stream))
    delivered = []
    if stream:
        results = []
        async for row in response:
            delivered.append(dict(row.metadata))
            results.append(row)
        assert delivered == [row.metadata for row in results]
        return results
    return response


def pending(*entries):
    return {
        "strategy_type": "bfs",
        "visited": [ROOT, *(entry["url"] for entry in entries)],
        "pending": list(entries),
        "depths": {ROOT: 0, **{entry["url"]: 1 for entry in entries}},
        "pages_crawled": 1,
        "cancelled": False,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_score_belongs_to_requested_result_and_survives_resume(stream):
    snapshots = []

    async def checkpoint(state):
        snapshots.append(json.loads(json.dumps(state, allow_nan=False)))

    scorer = RecordingScorer(SCORES)
    strategy = BFSDeepCrawlStrategy(
        max_depth=1, url_scorer=scorer, score_threshold=-0.5, on_state_change=checkpoint
    )
    seed, *children = await run(strategy, stream)
    assert "score" not in seed.metadata
    assert [row.url for row in children] == [HIGH, FAILED, ZERO]
    assert {row.url: row.metadata["score"] for row in children} == SCORES
    assert all(row.metadata["retained"] == row.url for row in children)
    assert all(row.metadata["parent_url"] == ROOT for row in children)
    assert children[0].redirected_url == children[2].redirected_url == REDIRECT
    assert not children[1].success
    assert scorer.calls == list(SCORES)
    assert snapshots[0]["pending"] == [
        {"url": url, "parent_url": ROOT, "score": score}
        for url, score in SCORES.items()
    ]

    no_rescore = RecordingScorer({})
    resumed = BFSDeepCrawlStrategy(
        max_depth=1, url_scorer=no_rescore, resume_state=snapshots[0]
    )
    rows = await run(resumed, stream)
    assert {row.url: row.metadata["score"] for row in rows} == SCORES
    assert no_rescore.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("first_score", [{}, {"score": 0.0}])
async def test_duplicate_pending_scores_follow_first_parent(stream, first_score):
    state = pending(
        {"url": ZERO, "parent_url": ROOT, **first_score},
        {"url": ZERO, "parent_url": HIGH, "score": SCORES[HIGH]},
    )
    scores = RecordingScorer({})
    rows = await run(
        BFSDeepCrawlStrategy(max_depth=1, url_scorer=scores, resume_state=state), stream
    )
    assert [row.url for row in rows] == [ZERO, ZERO]
    for row in rows:
        assert row.metadata == {
            "retained": ZERO,
            "parent_url": ROOT,
            "depth": 1,
            **first_score,
        }
    assert scores.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_resumed_frontier_keeps_score_when_capped(stream):
    state = pending(
        {"url": FAILED, "parent_url": ROOT, "score": SCORES[FAILED]},
        {"url": HIGH, "parent_url": ROOT, "score": SCORES[HIGH]},
    )
    crawler = FixtureCrawler()
    rows = await run(
        BFSDeepCrawlStrategy(max_depth=1, max_pages=2, resume_state=state),
        stream,
        crawler,
    )
    assert crawler.requested == [FAILED]
    assert len(rows) == 1 and rows[0].metadata["score"] == SCORES[FAILED]


@pytest.mark.asyncio
async def test_cancelled_frontier_checkpoint_uses_only_json_scores():
    state = pending(
        {"url": ZERO, "parent_url": ROOT, "score": 0.0},
        {"url": FAILED, "parent_url": ROOT, "score": "unavailable"},
        {"url": HIGH, "parent_url": ROOT, "score": float("inf")},
    )
    snapshots = []

    async def checkpoint(state):
        snapshots.append(json.loads(json.dumps(state, allow_nan=False)))

    strategy = BFSDeepCrawlStrategy(
        max_depth=1,
        resume_state=state,
        should_cancel=lambda: True,
        on_state_change=checkpoint,
    )
    assert await run(strategy, False) == []
    assert snapshots[0]["cancelled"]
    assert snapshots[0]["pending"] == [
        {"url": ZERO, "parent_url": ROOT, "score": 0.0},
        {"url": FAILED, "parent_url": ROOT},
        {"url": HIGH, "parent_url": ROOT},
    ]


@pytest.mark.asyncio
async def test_discovery_hook_accepts_url_parent_pair_list():
    strategy = BFSDeepCrawlStrategy(max_depth=1, url_scorer=RecordingScorer(SCORES))
    result = (await FixtureCrawler().arun_many([ROOT], CrawlerRunConfig()))[0]
    next_level = []
    await strategy.link_discovery(result, ROOT, 0, set(), next_level, {ROOT: 0})
    assert next_level == [(url, ROOT) for url in SCORES]
    assert result.metadata == {"retained": ROOT}
