"""Values returned by RegexExtractionStrategy's built-in Email pattern.

The domain part could end in a dot, so when an address ended a sentence
the full stop came back as part of the address.
"""

import pytest

from crawl4ai import RegexExtractionStrategy


def _emails(text):
    strategy = RegexExtractionStrategy(pattern=RegexExtractionStrategy.Email)
    return [m["value"] for m in strategy.extract("u", text)]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Email us at support@crawl4ai.com.", ["support@crawl4ai.com"]),
        ("Write to sales@example.org. We reply fast.", ["sales@example.org"]),
        ("first.last@example.com...", ["first.last@example.com"]),
        ("Mail a.b+tag@mail.example.co.uk.", ["a.b+tag@mail.example.co.uk"]),
    ],
    ids=["end-of-text", "mid-text", "ellipsis", "multi-label"],
)
def test_email_leaves_out_sentence_full_stop(text, expected):
    assert _emails(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("a.b+tag@mail.example.co.uk, or", ["a.b+tag@mail.example.co.uk"]),
        ("x@sub-domain.example.com.au", ["x@sub-domain.example.com.au"]),
        (
            "Email us at support@crawl4ai.com or sales@example.org for inquiries.",
            ["support@crawl4ai.com", "sales@example.org"],
        ),
    ],
    ids=["co-uk", "subdomain", "two-addresses"],
)
def test_email_keeps_multi_label_domains(text, expected):
    assert _emails(text) == expected
