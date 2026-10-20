"""FreshnessScorer scores against the current year by default.

The default used to be a hard-coded 2024, and years after current_year are
discarded as invalid, so from 2025 on current content scored like an undated
URL (0.5) and 2024 content scored highest.
"""

from datetime import date

from crawl4ai.async_configs import from_serializable_dict, to_serializable_dict
from crawl4ai.deep_crawling.scorers import FreshnessScorer


def test_default_scores_this_year_highest():
    this_year = date.today().year
    scorer = FreshnessScorer()

    newest = scorer.score(f"https://example.com/blog/{this_year}/01/02/post")
    last_year = scorer.score(f"https://example.com/blog/{this_year - 1}/post")
    old = scorer.score(f"https://example.com/blog/{this_year - 6}/post")
    undated = scorer.score("https://example.com/about")

    assert newest == 1.0
    assert newest > last_year > old
    assert newest > undated


def test_explicit_current_year_is_still_honoured():
    scorer = FreshnessScorer(current_year=2024)
    assert scorer.score("https://example.com/2024/post") == 1.0
    # later years are treated as invalid relative to the given year
    assert scorer.score("https://example.com/2026/post") == 0.5


def test_default_year_is_not_pinned_by_dump():
    # A default scorer dumps without a year, so a loaded config keeps using
    # the current year instead of the year it was saved in.
    serialized = to_serializable_dict(FreshnessScorer())
    assert "current_year" not in serialized["params"]

    back = from_serializable_dict(serialized)
    assert back.current_year is None
    assert back.score(f"https://example.com/{date.today().year}/post") == 1.0


def test_explicit_year_survives_dump():
    back = from_serializable_dict(to_serializable_dict(FreshnessScorer(current_year=2024)))
    assert back.current_year == 2024
    assert back.score("https://example.com/2024/post") == 1.0
