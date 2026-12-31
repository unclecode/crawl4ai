"""CosineStrategy must not crash on pages with little text.

A semantic filter had nothing to embed on an empty page, one remaining text chunk
has no pair to cluster, and clusters that all miss the word threshold leave
nothing to tag. Each raised, which failed the whole crawl.
"""

import asyncio
from types import SimpleNamespace

import numpy as np
import pytest

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.extraction_strategy import CosineStrategy

LONG = "The quick brown fox jumps over the lazy dog near the river bank."


def make_strategy(semantic_filter=None):
    """A CosineStrategy with the two downloaded models replaced by stubs."""
    strategy = CosineStrategy.__new__(CosineStrategy)
    strategy.DEL = "<|DEL|>"
    strategy.input_format = "markdown"
    strategy.semantic_filter = semantic_filter
    strategy.word_count_threshold = 10
    strategy.max_dist = 0.2
    strategy.linkage_method = "ward"
    strategy.sim_threshold = 0.3
    strategy.verbose = False
    strategy.device = SimpleNamespace(type="cpu")
    # np.vstack raises on an empty list, like the real get_embeddings
    strategy.get_embeddings = lambda texts, **kwargs: np.vstack(
        [[1.0, len(text)] for text in texts]
    )

    def nlp(texts):
        if not texts:  # the real tokenizer raises this on an empty batch
            raise IndexError("list index out of range")
        return [["tag"] for _ in texts]

    strategy.nlp = nlp
    return strategy


@pytest.mark.parametrize("semantic_filter", [None, "fox"])
@pytest.mark.parametrize("sections", [[], [""]])
def test_no_chunks(semantic_filter, sections):
    pytest.importorskip("sklearn")
    assert make_strategy(semantic_filter).run("https://example.com", sections) == []


@pytest.mark.parametrize("semantic_filter", [None, "fox"])
def test_single_chunk_is_returned(semantic_filter):
    pytest.importorskip("sklearn")
    blocks = make_strategy(semantic_filter).run("https://example.com", [LONG])
    assert blocks == [{"index": 1, "tags": ["tag"], "content": LONG}]


@pytest.mark.parametrize("count", [2, 3])
def test_semantic_filter_leaving_one_chunk(count):
    pytest.importorskip("sklearn")
    # fewer than four chunks: the filter keeps max(1, n // 2) == 1 of them
    blocks = make_strategy("fox").run("https://example.com", [LONG] * count)
    assert [block["content"] for block in blocks] == [LONG]


def test_no_cluster_reaches_the_word_threshold():
    pytest.importorskip("scipy")
    assert make_strategy().run("https://example.com", ["Hello", "Goodbye"]) == []


def test_several_chunks_still_cluster():
    pytest.importorskip("scipy")
    blocks = make_strategy().run("https://example.com", [LONG, LONG])
    assert [block["content"] for block in blocks] == [f"{LONG} {LONG}"]


@pytest.mark.parametrize("semantic_filter", [None, "fox"])
def test_short_page_keeps_its_markdown(semantic_filter):
    pytest.importorskip("sklearn")

    async def crawl():
        config = CrawlerRunConfig(extraction_strategy=make_strategy(semantic_filter))
        async with AsyncWebCrawler(
            crawler_strategy=AsyncHTTPCrawlerStrategy(), verbose=False
        ) as crawler:
            return await crawler.arun(
                "raw:<html><body><p>Hello</p></body></html>", config=config
            )

    result = asyncio.run(crawl())
    assert result.success, result.error_message
    assert "Hello" in result.markdown.raw_markdown
    assert result.extracted_content == "[]"
