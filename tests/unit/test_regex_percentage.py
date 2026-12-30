"""The built-in percentage pattern must keep the direction of a change."""

import pytest

from crawl4ai import RegexExtractionStrategy


@pytest.mark.parametrize("value", ["-3.5%", "+2%", "−4%", "95.7%"])
def test_percentage_keeps_sign_in_value_and_span(value):
    strategy = RegexExtractionStrategy(pattern=RegexExtractionStrategy.Percentage)
    prefix = "Quarterly change: "
    (match,) = strategy.extract("u", f"{prefix}{value}.")

    assert match["value"] == value
    assert match["span"] == [len(prefix), len(prefix) + len(value)]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("10-15%", ["15%"]),
        ("10%-15%", ["10%", "15%"]),
        ("sub-3% mortgage rates", ["3%"]),
    ],
)
def test_percentage_does_not_treat_hyphen_as_minus(text, expected):
    strategy = RegexExtractionStrategy(pattern=RegexExtractionStrategy.Percentage)

    assert [m["value"] for m in strategy.extract("u", text)] == expected
