"""Table grid expansion: <th> row headers, colspan and rowspan.

Issue #2258: body rows were collected with `.//td`, so a `<th scope="row">`
key column was dropped and every following cell shifted left; `rowspan` was
ignored entirely, so a spanning value never reached the rows it covers.

https://github.com/unclecode/crawl4ai/issues/2258
"""

import time

import pytest
from lxml import html as lhtml

from crawl4ai import DefaultTableExtraction
from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy


def _extract(html: str):
    # Wrap the snippet so fromstring always returns a container element.
    return DefaultTableExtraction().extract_tables(lhtml.fromstring(f"<div>{html}</div>"))


def test_th_row_headers_in_body_are_kept():
    """A <th scope="row"> key column must stay the first column."""
    tables = _extract("""
    <table>
    <tr><th></th><th>Feature A</th><th>Feature B</th></tr>
    <tr><th scope="row">Item 1</th><td>yes</td><td>yes</td></tr>
    <tr><th scope="row">Item 2</th><td>no</td><td>yes</td></tr>
    </table>""")
    assert len(tables) == 1
    assert tables[0]["headers"] == ["", "Feature A", "Feature B"]
    assert tables[0]["rows"] == [["Item 1", "yes", "yes"], ["Item 2", "no", "yes"]]


def test_rowspan_value_repeats_into_covered_rows():
    """A rowspan cell's value appears in every row it covers."""
    tables = _extract("""
    <table>
    <thead><tr><th>Group</th><th>Option X</th><th>Option Y</th></tr></thead>
    <tbody>
    <tr><td rowspan="2">Group 1</td><td>value x</td><td>value y</td></tr>
    <tr><td colspan="2">note that applies to X and Y</td></tr>
    </tbody></table>""")
    assert len(tables) == 1
    assert tables[0]["headers"] == ["Group", "Option X", "Option Y"]
    assert tables[0]["rows"] == [
        ["Group 1", "value x", "value y"],
        ["Group 1", "note that applies to X and Y", "note that applies to X and Y"],
    ]


def test_rowspan_does_not_leak_past_a_short_row():
    """A span in the last column must land in the short row, not the next one.

    Regression guard: carrying rowspan state between rows and advancing it
    cell-by-cell stops early on a short row, leaving the span live so it
    overwrites a real value one row further down.
    """
    tables = _extract("""
    <table>
    <thead><tr><th>H1</th><th>H2</th><th>H3</th></tr></thead>
    <tbody>
    <tr><td>a</td><td>b</td><td rowspan="2">SPAN</td></tr>
    <tr><td>c</td></tr>
    <tr><td>x</td><td>y</td><td>z</td></tr>
    </tbody></table>""")
    assert tables[0]["rows"] == [
        ["a", "b", "SPAN"],
        ["c", "", "SPAN"],
        ["x", "y", "z"],
    ]


def test_rowspan_and_colspan_on_the_same_cell():
    """A cell spanning both ways fills the whole rectangle it covers."""
    tables = _extract("""
    <table>
    <thead><tr><th>A</th><th>B</th><th>C</th><th>D</th></tr></thead>
    <tbody>
    <tr><td rowspan="2" colspan="2">BIG</td><td>c1</td><td>d1</td></tr>
    <tr><td>c2</td><td>d2</td></tr>
    </tbody></table>""")
    assert tables[0]["rows"] == [
        ["BIG", "BIG", "c1", "d1"],
        ["BIG", "BIG", "c2", "d2"],
    ]


def test_rowspan_reaching_past_the_last_row_is_clamped():
    """An over-long rowspan must not invent rows or raise."""
    tables = _extract("""
    <table>
    <thead><tr><th>A</th><th>B</th></tr></thead>
    <tbody>
    <tr><td rowspan="9">X</td><td>b1</td></tr>
    <tr><td>b2</td></tr>
    </tbody></table>""")
    assert tables[0]["rows"] == [["X", "b1"], ["X", "b2"]]


def test_plain_table_without_spans_is_unchanged():
    """Regression guard for the common case."""
    tables = _extract("""
    <table>
    <thead><tr><th>Name</th><th>Qty</th><th>Price</th></tr></thead>
    <tbody>
    <tr><td>Widget</td><td>2</td><td>10</td></tr>
    <tr><td>Gadget</td><td>5</td><td>25</td></tr>
    </tbody></table>""")
    assert tables[0]["headers"] == ["Name", "Qty", "Price"]
    assert tables[0]["rows"] == [["Widget", "2", "10"], ["Gadget", "5", "25"]]


def test_key_value_first_row_is_not_mistaken_for_a_header():
    """A first row of <th scope="row"> + <td> is data, not a header row.

    Real pages (Wikipedia infoboxes) open a two-column key/value table with
    such a row. Treating it as the header would drop it from `rows`.
    """
    tables = _extract("""
    <table>
    <tr><th scope="row">Food</th><td>Apple pie</td></tr>
    <tr><th scope="row">Drink</th><td>Apple cider</td></tr>
    </table>""")
    assert tables[0]["headers"] == ["Column 1", "Column 2"]
    assert not tables[0]["metadata"]["has_headers"]
    assert tables[0]["rows"] == [["Food", "Apple pie"], ["Drink", "Apple cider"]]


def test_absurd_spans_are_clamped_instead_of_exploding():
    """rowspan * colspan is a product, and scraped HTML is untrusted.

    One crafted cell must not be able to hang the crawl. rowspan is bounded by
    the rows that exist, colspan by the HTML Standard's cap.
    """
    html = """
    <table>
    <thead><tr><th>A</th><th>B</th></tr></thead>
    <tbody>
    <tr><td rowspan="1000000" colspan="1000000">X</td><td>b1</td></tr>
    <tr><td>c1</td><td>c2</td></tr>
    </tbody></table>"""
    started = time.perf_counter()
    tables = _extract(html)
    elapsed = time.perf_counter() - started

    assert elapsed < 2, f"clamping regressed: took {elapsed:.1f}s"
    rows = tables[0]["rows"]
    assert len(rows) == 2, "rowspan must not invent rows beyond the table"
    limit = DefaultTableExtraction.COLSPAN_LIMIT
    assert all(len(row) <= limit for row in rows), "colspan must be capped"


def test_invalid_span_attribute_counts_as_one():
    """Browsers treat junk spans as 1; parsing must not raise on them."""
    tables = _extract("""
    <table>
    <thead><tr><th>A</th><th>B</th></tr></thead>
    <tbody>
    <tr><td colspan="100%">a</td><td>b</td></tr>
    <tr><td rowspan="lots">c</td><td>d</td></tr>
    <tr><td colspan="-3">e</td><td>f</td></tr>
    </tbody></table>""")
    assert tables[0]["rows"] == [["a", "b"], ["c", "d"], ["e", "f"]]


def test_header_colspan_is_clamped():
    """The header row is untrusted too: colspan there feeds headers.extend()
    and the padding of every body row, so it gets the same cap as the grid."""
    limit = DefaultTableExtraction.COLSPAN_LIMIT
    body = "<tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr>"
    header = '<tr><th colspan="20000000">H</th><th>H2</th></tr>'
    for html in (f"<table><thead>{header}</thead><tbody>{body}</tbody></table>",
                 f"<table>{header}{body}</table>"):
        data = DefaultTableExtraction().extract_table_data(lhtml.fromstring(html))
        assert len(data["headers"]) == limit + 1
        assert all(len(row) == limit + 1 for row in data["rows"])


def test_invalid_header_colspan_counts_as_one():
    html = """<table><thead><tr><th colspan="100%">A</th><th colspan="x">B</th></tr></thead>
    <tbody><tr><td>a</td><td>b</td></tr></tbody></table>"""
    data = DefaultTableExtraction().extract_table_data(lhtml.fromstring(html))
    assert data["headers"] == ["A", "B"]


def test_scoped_row_header_does_not_limit_later_row_width():
    tables = _extract("""
        <table><tbody>
        <tr><th scope="ROW">Food</th><td>Apple pie</td></tr>
        <tr><th scope="row">Drink</th><td>Apple cider</td><td>cold</td></tr>
        </tbody></table>
        """)
    assert tables[0]["headers"] == ["Column 1", "Column 2", "Column 3"]
    assert tables[0]["rows"] == [
        ["Food", "Apple pie", ""],
        ["Drink", "Apple cider", "cold"],
    ]
    assert tables[0]["metadata"]["column_count"] == 3


def test_scoped_rowgroup_header_stays_in_the_data_grid():
    tables = _extract("""
        <table><tbody>
        <tr><th scope="rowgroup" rowspan="2">Fruit</th><td>Apple</td></tr>
        <tr><td>Orange</td><td>Blood orange</td></tr>
        </tbody></table>
        """)
    assert tables[0]["headers"] == ["Column 1", "Column 2", "Column 3"]
    assert tables[0]["rows"] == [
        ["Fruit", "Apple", ""],
        ["Fruit", "Orange", "Blood orange"],
    ]
    assert not tables[0]["metadata"]["has_headers"]


@pytest.mark.parametrize(
    "column_scope",
    ["", ' scope=""', ' scope="unknown"', ' scope="col"', ' scope="COLGROUP"'],
    ids=["omitted", "empty", "invalid", "col", "colgroup"],
)
def test_mixed_first_row_keeps_column_headers(column_scope):
    markup = f"""
    <main><table><caption>Quarterly revenue</caption><tbody>
    <tr><th scope="row">Quarter</th><th id="q1"{column_scope}>Q1</th>
    <th id="q2"{column_scope}>Q2</th></tr>
    <tr><th scope="row">Retail</th><td headers="q1">120</td>
    <td headers="q2">150</td></tr>
    </tbody></table></main>
    """
    extraction = DefaultTableExtraction()
    (direct,) = extraction.extract_tables(lhtml.fromstring(markup))
    scraped = LXMLWebScrapingStrategy().scrap(
        "https://example.test/revenue", markup, table_extraction=extraction
    )
    assert scraped.success
    (result_table,) = scraped.media.tables
    assert result_table == direct
    assert direct["headers"] == ["Quarter", "Q1", "Q2"]
    assert direct["rows"] == [["Retail", "120", "150"]]
    assert direct["metadata"]["has_headers"] is True
    assert direct["metadata"]["column_count"] == 3
    assert direct["metadata"]["row_count"] == 1


def test_mixed_first_row_tolerates_an_invalid_header_colspan():
    table = lhtml.fromstring(
        '<table><tr><th scope="row">Region</th><th colspan="100%">Sales</th></tr>'
        '<tr><th scope="row">East</th><td>42</td></tr></table>'
    )
    data = DefaultTableExtraction().extract_table_data(table)
    assert data["headers"] == ["Region", "Sales"]
    assert data["rows"] == [["East", "42"]]
