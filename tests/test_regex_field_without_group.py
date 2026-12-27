"""
A "regex" field whose pattern has no capture group should return the whole
match instead of losing the value (or, in baseFields, raising IndexError).
See #1321.
"""
import pytest

from crawl4ai.extraction_strategy import (
    JsonCssExtractionStrategy,
    JsonLxmlExtractionStrategy,
    JsonXPathExtractionStrategy,
)

HTML = '<div class="item"><a class="link" href="/item/4521">Posted 12/03/2026</a></div>'


@pytest.mark.parametrize(
    "strategy_cls, base, link",
    [
        (JsonCssExtractionStrategy, "div.item", "a.link"),
        (JsonLxmlExtractionStrategy, "div.item", "a.link"),
        (JsonXPathExtractionStrategy, "//div[@class='item']", ".//a"),
    ],
)
def test_regex_field_without_group_returns_whole_match(strategy_cls, base, link):
    schema = {
        "name": "items",
        "baseSelector": base,
        "fields": [
            {"name": "date", "selector": link, "type": "regex",
             "pattern": r"\d{2}/\d{2}/\d{4}"},
            {"name": "date_grouped", "selector": link, "type": "regex",
             "pattern": r"Posted (\d{2})/"},
        ],
    }
    result = strategy_cls(schema).extract("https://example.com", HTML)
    assert result == [{"date": "12/03/2026", "date_grouped": "12"}]


def test_regex_base_field_without_group_does_not_raise():
    schema = {
        "name": "items",
        "baseSelector": "a.link",
        "baseFields": [
            {"name": "id", "type": ["attribute", "regex"],
             "attribute": "href", "pattern": r"\d+"},
        ],
        "fields": [],
    }
    result = JsonCssExtractionStrategy(schema).extract("https://example.com", HTML)
    assert result == [{"id": "4521"}]


def test_explicit_group_is_still_honored():
    schema = {
        "name": "items",
        "baseSelector": "div.item",
        "fields": [
            {"name": "month", "selector": "a.link", "type": "regex",
             "pattern": r"(\d{2})/(\d{2})", "group": 2},
            {"name": "whole", "selector": "a.link", "type": "regex",
             "pattern": r"(\d{2})/(\d{2})", "group": 0},
        ],
    }
    result = JsonCssExtractionStrategy(schema).extract("https://example.com", HTML)
    assert result == [{"month": "03", "whole": "12/03"}]
