"""Selectors and URLs reach the browser as written.

The compiler puts them in single-quoted JavaScript strings. Without escaping,
a quote ends the string early and the JavaScript no longer parses, and a
backslash is dropped, so `.md\\:flex` is queried as `.md:flex`.
"""

import pytest

from crawl4ai.script import compile as compile_c4a

SELECTOR = r"input[name='q'].md\:flex"
ESCAPED = r"'input[name=\'q\'].md\\:flex'"


@pytest.mark.parametrize(
    "script",
    [
        "CLICK `{s}`",
        "DOUBLE_CLICK `{s}`",
        "RIGHT_CLICK `{s}`",
        "CLEAR `{s}`",
        'SET `{s}` "Ann"',
        "WAIT `{s}` 2",
        "IF (EXISTS `{s}`) THEN RELOAD",
        "IF (NOT EXISTS `{s}`) THEN RELOAD",
    ],
)
def test_selector_is_escaped(script):
    result = compile_c4a(script.format(s=SELECTOR))

    assert result.success, result.first_error
    assert f"querySelector({ESCAPED})" in result.js_code[0]


def test_url_is_escaped():
    result = compile_c4a("GO https://example.com/search?q=o'brien")

    assert result.success, result.first_error
    assert result.js_code == [
        r"window.location.href = 'https://example.com/search?q=o\'brien';"
    ]
