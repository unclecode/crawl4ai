"""CosineStrategy must not crash on pages with little text.

One remaining text chunk has no pair to cluster, and clusters that all miss the
word threshold leave nothing to tag. Both raised, which failed the whole crawl.
"""

from types import SimpleNamespace

import numpy as np
import pytest

from crawl4ai.extraction_strategy import CosineStrategy

LONG = "The quick brown fox jumps over the lazy dog near the river bank."


def make_strategy(semantic_filter=None):
    """A CosineStrategy with the two downloaded models replaced by stubs."""
    strategy = CosineStrategy.__new__(CosineStrategy)
    strategy.DEL = "<|DEL|>"
    strategy.semantic_filter = semantic_filter
    strategy.word_count_threshold = 10
    strategy.max_dist = 0.2
    strategy.linkage_method = "ward"
    strategy.sim_threshold = 0.3
    strategy.verbose = False
    strategy.device = SimpleNamespace(type="cpu")
    strategy.get_embeddings = lambda texts, **kwargs: np.array(
        [[1.0, len(text)] for text in texts]
    )

    def nlp(texts):
        if not texts:  # the real tokenizer raises this on an empty batch
            raise IndexError("list index out of range")
        return [["tag"] for _ in texts]

    strategy.nlp = nlp
    return strategy


def test_single_chunk_is_returned():
    blocks = make_strategy().run("https://example.com", [LONG])
    assert blocks == [{"index": 1, "tags": ["tag"], "content": LONG}]


def test_semantic_filter_leaving_one_chunk():
    pytest.importorskip("sklearn")
    # fewer than four chunks: the filter keeps max(1, n // 2) == 1 of them
    blocks = make_strategy("fox").run("https://example.com", [LONG, LONG, LONG])
    assert [block["content"] for block in blocks] == [LONG]


def test_no_cluster_reaches_the_word_threshold():
    pytest.importorskip("scipy")
    assert make_strategy().run("https://example.com", ["Hello", "Goodbye"]) == []


def test_several_chunks_still_cluster():
    pytest.importorskip("scipy")
    blocks = make_strategy().run("https://example.com", [LONG, LONG])
    assert [block["content"] for block in blocks] == [f"{LONG} {LONG}"]
