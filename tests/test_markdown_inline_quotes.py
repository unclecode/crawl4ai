import pytest

from crawl4ai.html2text import CustomHTML2Text


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        (
            "<p>She said <q>outer <q>inner</q> outer</q>.</p>",
            "She said “outer “inner” outer”.",
        ),
        (
            "<p><q>outer <q>middle <q>inner</q></q></q></p>",
            "“outer “middle “inner”””",
        ),
        (
            "<p>She said <q>one</q>, then <q>two</q>.</p>",
            "She said “one”, then “two”.",
        ),
    ],
    ids=["nested", "three-levels", "siblings"],
)
def test_html_quote_tags_use_matching_delimiters(html, expected):
    converter = CustomHTML2Text()
    converter.update_params(open_quote="“", close_quote="”")

    assert converter.handle(html).strip() == expected


def test_default_quote_delimiters():
    assert CustomHTML2Text().handle("<p><q>one</q></p>").strip() == '"one"'


def test_explicitly_preserved_quote_remains_html():
    converter = CustomHTML2Text()
    converter.update_params(open_quote="“", close_quote="”", preserve_tags=["q"])

    assert converter.handle("<q>one</q>").strip() == "<q>one</q>"
