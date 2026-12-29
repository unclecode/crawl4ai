import json

from crawl4ai.adaptive_crawler import AdaptiveCrawler, CrawlState
from crawl4ai.models import CrawlResult


def test_export_preserves_first_crawl_position(tmp_path):
    first, second, unknown = [f"https://example.org/{x}" for x in ("a", "b", "c")]
    crawler = AdaptiveCrawler()
    crawler.state = CrawlState(
        crawl_order=[first, second, first],
        knowledge_base=[
            CrawlResult(url=url, success=True, html="")
            for url in (second, unknown, first, first)
        ],
    )
    output = tmp_path / "knowledge.jsonl"

    def export_positions():
        crawler.export_knowledge_base(output)
        return [
            json.loads(line)["crawl_metadata"]["crawl_order"]
            for line in output.read_text(encoding="utf-8").splitlines()
        ]

    assert export_positions() == [2, 0, 1, 1]

    # A later export must reflect new crawl results.
    crawler.state.crawl_order.append(unknown)
    assert export_positions() == [2, 4, 1, 1]
