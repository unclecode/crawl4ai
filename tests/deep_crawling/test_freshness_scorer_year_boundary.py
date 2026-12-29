"""FreshnessScorer reads a year only where the digits really are a year.

The year pattern had no right-hand boundary, so the first four digits of a
numeric ID counted as a year, and in a range such as 2023-2024 the "-20" of the
second year was consumed as a month.
"""

import pytest

from crawl4ai.deep_crawling.scorers import FreshnessScorer

UNDATED = 0.5


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/questions/20123456/how-to",
        "https://example.com/questions/19712345/how-to",
        "https://example.com/item-20261234567",
        "https://example.com/p/20245",
        "https://example.com/p/2024139",
        "https://example.com/p/202413",
        "https://example.com/p/20240532",
        "https://example.com/p/2024123",
    ],
)
def test_longer_numbers_are_not_years(url):
    assert FreshnessScorer(current_year=2026).score(url) == UNDATED


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/season-2023-2024",
        "https://example.com/2023/2024/calendar",
        "https://example.com/report_2023_2024.pdf",
        "https://example.com/2024-2023",
    ],
)
def test_latest_year_of_a_range_is_used(url):
    assert FreshnessScorer(current_year=2024).score(url) == 1.0


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/2024",
        "https://example.com/2024/",
        "https://example.com/2024.html",
        "https://example.com/2024?page=2",
        "https://example.com/2024/05/post",
        "https://example.com/2024/05/01/post",
        "https://example.com/2024/5/1/post",
        "https://example.com/post-2024-05-01",
        "https://example.com/post_2024_05_01",
        "https://example.com/202405/post",
        "https://example.com/20240501/post",
        "https://example.com/20240501T120000Z",
        "https://example.com/article/202405011234001",
        "https://web.archive.org/web/20240501235959/https://example.com/",
    ],
)
def test_dates_are_still_recognized(url):
    assert FreshnessScorer(current_year=2024).score(url) == 1.0
