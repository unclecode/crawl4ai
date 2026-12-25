"""Token boundaries for the built-in TwitterHandle pattern."""

import pytest

from crawl4ai import RegexExtractionStrategy


@pytest.mark.parametrize(
    "pattern",
    [
        RegexExtractionStrategy.TwitterHandle,
        RegexExtractionStrategy.Email | RegexExtractionStrategy.TwitterHandle,
        RegexExtractionStrategy.All,
    ],
)
def test_email_domains_are_not_handles(pattern):
    text = "Email support@crawl4ai.com or sales@example.org, then follow @crawl4ai!"
    matches = RegexExtractionStrategy(pattern=pattern).extract("url", text)
    handles = [m for m in matches if m["label"] == "twitter_handle"]

    start = text.rindex("@crawl4ai")
    assert [(m["value"], m["span"]) for m in handles] == [
        ("@crawl4ai", [start, start + len("@crawl4ai")])
    ]
    if pattern & RegexExtractionStrategy.Email:
        assert [m["value"] for m in matches if m["label"] == "email"] == [
            "support@crawl4ai.com",
            "sales@example.org",
        ]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("@Abcde1234567890 @Abcde1234567890x", ["@Abcde1234567890"]),
        ("@@one @two@three", []),
        ("rt@example.org 名@example.org name+@example.org", []),
        ("(@A_1), @A_1. @x!", ["@A_1", "@A_1", "@x"]),
        ("RT@team 欢迎关注@team_7！", ["@team", "@team_7"]),
    ],
)
def test_handle_boundaries(text, expected):
    strategy = RegexExtractionStrategy(pattern=RegexExtractionStrategy.TwitterHandle)
    assert [m["value"] for m in strategy.extract("url", text)] == expected
