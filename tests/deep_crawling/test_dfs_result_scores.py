"""Each DFS result retains its own score when the crawler discovers children."""

import pytest

from crawl4ai import CrawlerRunConfig
from crawl4ai.deep_crawling import DFSDeepCrawlStrategy, KeywordRelevanceScorer
from crawl4ai.models import CrawlResult

ROOT = "https://example.com/"
BRANCH = ROOT + "branch"
LEAF = BRANCH + "/leaf"
SIBLING = ROOT + "other"
GRAPH = {
    ROOT: ["/branch", "/other"],
    BRANCH: ["/branch/leaf"],
    LEAF: [],
    SIBLING: [],
}


class FixtureCrawler:
    async def arun_many(self, *, urls, config):
        results = [
            CrawlResult(
                url=url,
                html="",
                success=True,
                links={
                    "internal": [{"href": href} for href in GRAPH[url]],
                    "external": [],
                },
                metadata={"title": url},
            )
            for url in urls
        ]
        if not config.stream:
            return results

        async def iterate():
            for result in results:
                yield result

        return iterate()


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True], ids=["batch", "stream"])
@pytest.mark.parametrize("with_scorer", [False, True], ids=["unscored", "scored"])
async def test_dfs_results_keep_their_own_score(stream, with_scorer):
    scorer = KeywordRelevanceScorer(["branch", "leaf"]) if with_scorer else None
    strategy = DFSDeepCrawlStrategy(max_depth=2, url_scorer=scorer)
    order = [ROOT, BRANCH, LEAF, SIBLING]
    scores = dict(zip(order, [0.0, 0.5, 1.0, 0.0], strict=True))
    if not with_scorer:
        scores = dict.fromkeys(order)
    config = CrawlerRunConfig(stream=stream)
    results = await strategy.arun(ROOT, FixtureCrawler(), config)

    if stream:
        retained = []
        async for result in results:
            assert result.metadata.get("score") == scores[result.url]
            retained.append(result)
        results = retained

    assert [result.url for result in results] == order
    assert [result.metadata["parent_url"] for result in results] == [
        None,
        ROOT,
        BRANCH,
        ROOT,
    ]
    assert [result.metadata["title"] for result in results] == order
    assert [result.metadata.get("score") for result in results] == list(scores.values())
