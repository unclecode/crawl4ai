"""Offline checks for AdaptiveCrawler's JSONL knowledge base import."""

import asyncio
import json

import pytest

from crawl4ai import AdaptiveCrawler, CrawlState
from crawl4ai.models import CrawlResult, MarkdownGenerationResult


def test_knowledge_base_round_trip_preserves_ranking(tmp_path):
    source = AdaptiveCrawler()
    source.state = CrawlState(query="vector search")
    for name, text in [("other", "about storage"), ("match", "vector search")]:
        source.state.knowledge_base.append(
            CrawlResult(
                url=f"https://example.com/{name}",
                html="",
                success=True,
                markdown=MarkdownGenerationResult(
                    raw_markdown=text,
                    markdown_with_citations=text,
                    references_markdown="",
                ),
            )
        )

    path = tmp_path / "knowledge.jsonl"
    source.export_knowledge_base(path)
    restored = AdaptiveCrawler()
    asyncio.run(restored.import_knowledge_base(path))

    assert restored.get_relevant_content() == source.get_relevant_content()
    assert restored.state.query == source.state.query


def test_import_preserves_existing_query(tmp_path):
    crawler = AdaptiveCrawler()
    crawler.state = CrawlState(query="current")
    path = tmp_path / "knowledge.jsonl"
    path.write_text('{"query": "previous", "content": "current"}\n', encoding="utf-8")

    asyncio.run(crawler.import_knowledge_base(path))

    assert crawler.state.query == "current"
    assert crawler.get_relevant_content()[0]["score"] == 1.0


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [{}],
        [{"query": None}],
        [{"query": ["invalid"]}],
        [{"query": "one"}, {"query": "two"}, {"query": "one"}],
        [{}, {"query": "two"}],
        [{"query": "one"}, {}],
    ],
)
def test_import_without_a_consistent_query(tmp_path, rows):
    path = tmp_path / "knowledge.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    crawler = AdaptiveCrawler()

    asyncio.run(crawler.import_knowledge_base(path))

    assert crawler.state.query == ""
    assert len(crawler.state.knowledge_base) == len(rows)
    assert all(row["score"] == 0.0 for row in crawler.get_relevant_content())
