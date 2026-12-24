"""Regression tests for merge_chunks token-budget accounting.

merge_chunks documents target_size/overlap as token budgets and
word_token_ratio as the multiplier estimating tokens from words, and
promises chunks that do not exceed the target token size. The old
distribution loop counted one word as one token, so with the default
WORD_TOKEN_RATE of 1.3 a 2048-token threshold produced chunks of 2048
words (~2662 estimated tokens). The pre-allocated chunk count also
ignored the words duplicated by the overlap, so even at a ratio of 1.0
the last chunk could exceed the target.
"""

import pytest

from crawl4ai.utils import merge_chunks


def _words(n):
    return " ".join(f"w{i}" for i in range(n))


def test_word_token_ratio_limits_chunk_token_estimate():
    # 20 words at 2 tokens/word, 10-token target, 2-token overlap:
    # 5 words per chunk with a 1-word overlap.
    chunks = merge_chunks([_words(20)], target_size=10, overlap=2, word_token_ratio=2.0)
    assert chunks == [
        "w0 w1 w2 w3 w4",
        "w4 w5 w6 w7 w8",
        "w8 w9 w10 w11 w12",
        "w12 w13 w14 w15 w16",
        "w16 w17 w18 w19",
    ]
    assert all(len(chunk.split()) * 2.0 <= 10 for chunk in chunks)


def test_default_llm_chunking_parameters_stay_within_threshold():
    # crawl4ai.config defaults used by LLMExtractionStrategy._merge:
    # CHUNK_TOKEN_THRESHOLD=2048, OVERLAP_RATE=0.1 (overlap=204),
    # WORD_TOKEN_RATE=1.3.
    chunks = merge_chunks(
        [_words(4000)], target_size=2048, overlap=204, word_token_ratio=1.3
    )
    assert chunks
    assert all(len(chunk.split()) * 1.3 <= 2048 for chunk in chunks)
    # 204 tokens of overlap is 156 whole words at this ratio.
    first, second = chunks[0].split(), chunks[1].split()
    assert first[-156:] == second[:156]
    # No word is lost.
    seen = []
    for chunk in chunks:
        for word in chunk.split():
            if word not in seen:
                seen.append(word)
    assert seen == [f"w{i}" for i in range(4000)]


def test_overlap_duplication_does_not_overflow_last_chunk():
    # At a ratio of 1.0 the old pre-allocated chunk count ignored the
    # duplicated overlap words and returned a 12-word final chunk here.
    chunks = merge_chunks([_words(20)], target_size=10, overlap=2)
    assert [len(chunk.split()) for chunk in chunks] == [10, 10, 4]


def test_ratio_below_one_allows_more_words_per_chunk():
    chunks = merge_chunks([_words(30)], target_size=10, overlap=0, word_token_ratio=0.5)
    assert [len(chunk.split()) for chunk in chunks] == [20, 10]


def test_no_overlap_ratio_one_unchanged():
    chunks = merge_chunks([_words(25)], target_size=10)
    assert [len(chunk.split()) for chunk in chunks] == [10, 10, 5]
    assert chunks[0].split()[0] == "w0"
    assert chunks[-1].split()[-1] == "w24"


def test_overlap_at_least_target_size_still_progresses():
    chunks = merge_chunks([_words(20)], target_size=5, overlap=5)
    assert all(len(chunk.split()) <= 5 for chunk in chunks)
    assert chunks[-1].split()[-1] == "w19"


def test_empty_documents_return_no_chunks():
    assert merge_chunks([], target_size=10) == []
    assert merge_chunks(["", "   "], target_size=10) == []


def test_short_document_not_dropped_when_ratio_below_one():
    # int(1 * 0.5) == 0 made the old code skip this document entirely.
    assert merge_chunks(["hello"], target_size=10, word_token_ratio=0.5) == ["hello"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"target_size": 0},
        {"target_size": -1},
        {"target_size": 10, "word_token_ratio": 0},
        {"target_size": 10, "word_token_ratio": -1.3},
        {"target_size": 10, "overlap": -1},
    ],
)
def test_invalid_budgets_raise(kwargs):
    # word_token_ratio=0 previously returned [] and silently dropped
    # every document; target_size=0 raised ZeroDivisionError.
    with pytest.raises(ValueError):
        merge_chunks([_words(5)], **kwargs)
