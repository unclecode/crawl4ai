"""Built-in regex patterns next to Chinese, Japanese, Korean and Thai text.

These scripts put no space after a number and their characters count as word
characters, so a pattern ending in \\b missed the value or cut it short: Number
returned "5" for "5,000원".
"""

import pytest

from crawl4ai import RegexExtractionStrategy as Regex


def _values(pattern, text):
    return [m["value"] for m in Regex(pattern=pattern).extract("u", text)]


@pytest.mark.parametrize(
    "pattern, text, expected",
    [
        (Regex.Number, "가격은 5,000원입니다", ["5,000"]),
        (Regex.Number, "价格为1,299.50元", ["1,299.50"]),
        (Regex.Number, "価格は12,800円です", ["12,800"]),
        (Regex.Number, "ราคา1,500บาท", ["1,500"]),
        (Regex.Time24h, "오후 14:30에 시작", ["14:30"]),
        (Regex.PostalUS, "우편번호 06236입니다", ["06236"]),
        (Regex.PostalUK, "住所はSW1A 1AAです", ["SW1A 1AA"]),
        (Regex.HexColor, "색상은 #FF0000입니다", ["#FF0000"]),
        (Regex.CreditCard, "카드 4111111111111111로 결제", ["4111111111111111"]),
    ],
)
def test_value_touching_unspaced_text(pattern, text, expected):
    assert _values(pattern, text) == expected


@pytest.mark.parametrize(
    "pattern, text, expected",
    [
        # A letter that is written with spaces still ends no value.
        (Regex.Number, "10kg, 10кг, v2, x_1 and 5,000 USD", ["5,000"]),
        # Not a partial match of a longer number, in Thai digits either.
        (Regex.Number, "주문 12345번, ๑๒๓๔ บาท", []),
        (Regex.PostalUS, "번호 1234567번", []),
        (Regex.CreditCard, "번호 41111111111111112번", []),
    ],
)
def test_other_boundaries_are_unchanged(pattern, text, expected):
    assert _values(pattern, text) == expected


def test_custom_patterns_are_not_rewritten():
    strategy = Regex(custom={"n": r"\d+\b"})
    assert strategy.extract("u", "5원") == []
