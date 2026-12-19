import pytest
from lxml import html

from crawl4ai.table_extraction import DefaultTableExtraction


@pytest.mark.parametrize(
    "cell, expected",
    [
        ("line1<br>line2", "line1 line2"),
        ("line1 <br/> <br/> line2", "line1 line2"),
        ("<p>first</p><p>second</p>", "first second"),
        ("<ul><li>one</li><li>two</li></ul>", "one two"),
        ("Price<div>USD</div>", "Price USD"),
        ("H<sub>2</sub>O <b>bold</b>ness", "H2O boldness"),
    ],
)
def test_line_breaks_separate_words_in_headers_and_rows(cell, expected):
    table = html.fromstring(
        f"<table><tr><th>{cell}</th></tr><tr><td>{cell}</td></tr></table>"
    )
    before = html.tostring(table)

    data = DefaultTableExtraction().extract_table_data(table)

    assert data["headers"] == [expected]
    assert data["rows"] == [[expected]]
    assert html.tostring(table) == before


def test_thead_header_line_breaks():
    table = html.fromstring(
        "<table><thead><tr><th>Unit<br>price</th></tr></thead>"
        "<tbody><tr><td>1</td></tr></tbody></table>"
    )

    assert DefaultTableExtraction().extract_table_data(table)["headers"] == ["Unit price"]
