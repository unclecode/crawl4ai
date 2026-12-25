"""metadata["score"] must be the score of the page itself, not of a link on it."""

import pytest

from crawl4ai import CrawlerRunConfig
from crawl4ai.deep_crawling import (
    BestFirstCrawlingStrategy,
    BFSDeepCrawlStrategy,
    DFSDeepCrawlStrategy,
)
from crawl4ai.deep_crawling.scorers import KeywordRelevanceScorer
from crawl4ai.models import CrawlResult

ROOT = "https://example.com"
GUIDE = "https://example.com/python-guide"
ABOUT = "https://example.com/about"
LINKS = {ROOT: [GUIDE, ABOUT]}


class FakeCrawler:
    async def arun_many(self, urls, config, **kwargs):
        results = []
        for url in urls:
            result = CrawlResult(url=url, html="", success=True)
            hrefs = LINKS.get(url, [])
            result.links = {"internal": [{"href": h} for h in hrefs], "external": []}
            results.append(result)
        if not config.stream:
            return results

        async def stream():
            for result in results:
                yield result

        return stream()


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    "strategy_class",
    [BFSDeepCrawlStrategy, DFSDeepCrawlStrategy, BestFirstCrawlingStrategy],
)
async def test_score_belongs_to_the_page(strategy_class, stream):
    strategy = strategy_class(
        max_depth=1, url_scorer=KeywordRelevanceScorer(keywords=["python"])
    )
    config = CrawlerRunConfig(stream=stream)
    results = await strategy.arun(ROOT, FakeCrawler(), config)
    if stream:
        results = [result async for result in results]

    scores = {result.url: result.metadata["score"] for result in results}
    assert scores == {ROOT: 0.0, GUIDE: 1.0, ABOUT: 0.0}
