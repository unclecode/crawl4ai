import pytest

from crawl4ai.deep_crawling.scorers import (
    CompositeScorer,
    KeywordRelevanceScorer,
    PathDepthScorer,
    ScoringStats,
)


def test_empty_stats_returns_zero_without_poisoning_subsequent_updates():
    positive_stats = ScoringStats()
    assert positive_stats.get_average() == 0.0
    assert positive_stats.get_min() == 0.0
    assert positive_stats.get_max() == 0.0

    positive_stats.update(0.8)
    assert positive_stats.get_min() == pytest.approx(0.8)
    assert positive_stats.get_max() == pytest.approx(0.8)
    assert positive_stats.get_average() == pytest.approx(0.8)

    negative_stats = ScoringStats()
    assert negative_stats.get_max() == 0.0
    assert negative_stats.get_min() == 0.0

    negative_stats.update(-0.5)
    assert negative_stats.get_max() == pytest.approx(-0.5)
    assert negative_stats.get_min() == pytest.approx(-0.5)
    assert negative_stats.get_average() == pytest.approx(-0.5)


@pytest.mark.parametrize(
    "scores",
    [
        [0.2, 0.9, 0.4],
        [0.1, 0.5, 1.0],
        [1.0, 0.5, 0.1],
        [-2.0, -0.5, -1.0],
        [0.75],
        [0.0, 0.5, -0.25],
    ],
)
def test_tracks_min_max_and_average_across_score_sequences(scores):
    stats = ScoringStats()
    for score in scores:
        stats.update(score)

    expected_min = min(scores)
    expected_max = max(scores)
    expected_avg = sum(scores) / len(scores)

    for _ in range(2):
        assert stats.get_min() == pytest.approx(expected_min)
        assert stats.get_max() == pytest.approx(expected_max)
        assert stats.get_average() == pytest.approx(expected_avg)


def test_reading_stats_mid_stream_tracks_later_extremes():
    stats = ScoringStats()
    stats.update(0.5)
    assert stats.get_min() == pytest.approx(0.5)
    assert stats.get_max() == pytest.approx(0.5)

    stats.update(0.2)
    stats.update(0.9)
    assert stats.get_min() == pytest.approx(0.2)
    assert stats.get_max() == pytest.approx(0.9)
    assert stats.get_average() == pytest.approx((0.5 + 0.2 + 0.9) / 3)


def test_url_scorer_and_composite_scorer_record_true_min_max():
    keyword_scorer = KeywordRelevanceScorer(["python", "async"], weight=1.0)
    urls = [
        "https://example.com/about",
        "https://example.com/python",
        "https://example.com/python-async",
    ]
    for url in urls:
        keyword_scorer.score(url)

    assert keyword_scorer.stats.get_min() == pytest.approx(0.0)
    assert keyword_scorer.stats.get_max() == pytest.approx(1.0)
    assert keyword_scorer.stats.get_average() == pytest.approx(0.5)

    composite = CompositeScorer(
        [KeywordRelevanceScorer(["python"]), PathDepthScorer(optimal_depth=2)]
    )
    scores = [composite.score(url) for url in urls]

    assert composite.stats.get_min() == pytest.approx(min(scores))
    assert composite.stats.get_max() == pytest.approx(max(scores))
    assert composite.stats.get_average() == pytest.approx(sum(scores) / len(scores))
