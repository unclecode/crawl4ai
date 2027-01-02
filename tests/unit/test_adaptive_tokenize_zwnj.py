"""Tests for preserving intra-word Persian ZWNJ in StatisticalStrategy._tokenize."""

import asyncio
from types import SimpleNamespace

import pytest

from crawl4ai.adaptive_crawler import CrawlState, StatisticalStrategy
from crawl4ai.models import Link


def _make_doc(url: str, markdown: str) -> SimpleNamespace:
    return SimpleNamespace(
        url=url,
        markdown=SimpleNamespace(raw_markdown=markdown),
    )


def test_preserves_persian_zwnj_compound_words():
    strategy = StatisticalStrategy()

    cases = {
        "\u0628\u06cc\u200c\u0646\u0638\u06cc\u0631": [
            "\u0628\u06cc\u200c\u0646\u0638\u06cc\u0631"
        ],  # بی‌نظیر
        "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645": [
            "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645"
        ],  # می‌خواهم
        "\u06a9\u062a\u0627\u0628\u200c\u0647\u0627": [
            "\u06a9\u062a\u0627\u0628\u200c\u0647\u0627"
        ],  # کتاب‌ها
        "\u0628\u0631\u0646\u0627\u0645\u0647\u200c\u0646\u0648\u06cc\u0633\u06cc": [
            "\u0628\u0631\u0646\u0627\u0645\u0647\u200c\u0646\u0648\u06cc\u0633\u06cc"
        ],  # برنامه‌نویسی
        "\u0646\u0645\u06cc\u200c\u0634\u0648\u062f": [
            "\u0646\u0645\u06cc\u200c\u0634\u0648\u062f"
        ],  # نمی‌شود
    }
    for word, expected in cases.items():
        assert strategy._tokenize(word) == expected

    sentence = "می‌خواهم کتاب‌ها را با برنامه‌نویسی بی‌نظیر بخوانم ولی نمی‌شود"
    assert strategy._tokenize(sentence) == [
        "می\u200cخواهم",
        "کتاب\u200cها",
        "برنامه\u200cنویسی",
        "بی\u200cنظیر",
        "بخوانم",
        "ولی",
        "نمی\u200cشود",
    ]

    # Multiple internal ZWNJs inside a single word stay intact
    assert strategy._tokenize("کتاب\u200cهای\u200cمان") == ["کتاب\u200cهای\u200cمان"]


def test_coverage_distinguishes_zwnj_semantic_inversion():
    strategy = StatisticalStrategy()

    # Document contains only "نظیر" (comparable), not "بی‌نظیر" (unparalleled)
    state_nazir = CrawlState(query="بی\u200cنظیر")
    doc_nazir = _make_doc("https://example.com/nazir", "این کتاب نظیر ندارد")
    state_nazir.knowledge_base.append(doc_nazir)
    asyncio.run(strategy.update_state(state_nazir, [doc_nazir]))
    assert strategy._calculate_coverage(state_nazir) == 0.0

    # Document contains "بی‌نظیر"
    state_binazir = CrawlState(query="بی\u200cنظیر")
    doc_binazir = _make_doc("https://example.com/binazir", "این کتاب بی\u200cنظیر است")
    state_binazir.knowledge_base.append(doc_binazir)
    asyncio.run(strategy.update_state(state_binazir, [doc_binazir]))
    assert strategy._calculate_coverage(state_binazir) > 0.0

    # Reverse direction: querying "نظیر" must not match "بی‌نظیر"
    state_reverse = CrawlState(query="نظیر")
    state_reverse.knowledge_base.append(doc_binazir)
    asyncio.run(strategy.update_state(state_reverse, [doc_binazir]))
    assert strategy._calculate_coverage(state_reverse) == 0.0


def test_relevance_and_novelty_respect_zwnj():
    strategy = StatisticalStrategy()

    state = CrawlState(query="بی\u200cنظیر")
    doc_nazir = _make_doc("https://example.com/nazir", "این کتاب نظیر ندارد")
    state.knowledge_base.append(doc_nazir)
    asyncio.run(strategy.update_state(state, [doc_nazir]))

    link_nazir = Link(href="https://example.com/a", text="کتاب نظیر")
    link_binazir = Link(href="https://example.com/b", text="کتاب بی\u200cنظیر")
    assert strategy._calculate_relevance(link_nazir, state) == 0.0
    assert strategy._calculate_relevance(link_binazir, state) == 1.0

    # "بی‌نظیر" is unseen even though "نظیر" is already indexed
    link_only_binazir = Link(href="https://example.com/c", text="بی\u200cنظیر")
    assert strategy._calculate_novelty(link_only_binazir, state) == 1.0


@pytest.mark.parametrize(
    "text,expected",
    [
        ("کتاب\u200c", ["کتاب"]),
        ("\u200cکتاب", ["کتاب"]),
        ("\u200c\u200cکتاب\u200c\u200c", ["کتاب"]),
        ("بی\u200c\u200cنظیر", ["بی\u200cنظیر"]),
        ("بی\u200c\u200c\u200cنظیر", ["بی\u200cنظیر"]),
        ("\u200c\u200c\u200c", []),
        (" \u200c \u200c\u200c ", []),
        ("آب\u200c", []),
        ("\u200cآب", []),
        (
            "«بی\u200cنظیر»؛ برنامه\u200cنویسی، کتاب\u200cها!",
            ["بی\u200cنظیر", "برنامه\u200cنویسی", "کتاب\u200cها"],
        ),
        ("(می\u200cخواهم) و نمی\u200cشود؟", ["می\u200cخواهم", "نمی\u200cشود"]),
        ("کتاب\u200c،\u200cهای", ["کتاب", "های"]),
    ],
)
def test_zwnj_adversarial_edge_cases(text, expected):
    strategy = StatisticalStrategy()
    tokens = strategy._tokenize(text)
    assert tokens == expected
    for token in tokens:
        assert token != ""
        assert not token.startswith("\u200c")
        assert not token.endswith("\u200c")
        assert "\u200c\u200c" not in token


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "Hello, World! Python programming.",
            ["Hello", "World", "Python", "programming"],
        ),
        ("don't can't it's", ["don", "can"]),
        ("https://example.com/foo-bar?q=1", ["https", "example", "com", "foo", "bar"]),
        ("Übergrößenträger für Straße", ["Übergrößenträger", "für", "Straße"]),
        ("日本語 テスト 中文", ["日本語", "テスト"]),
        ("12 123 2026", ["123", "2026"]),
        ("a to is the cat dog", ["the", "cat", "dog"]),
        ("", []),
        ("   \t\n  ", []),
        ("!!! ... ---", []),
    ],
)
def test_non_regression_multilingual_and_ascii(text, expected):
    strategy = StatisticalStrategy()
    assert strategy._tokenize(text) == expected
