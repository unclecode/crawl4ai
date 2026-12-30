"""Tests for single-pass table scoring in DefaultTableExtraction.is_data_table.

Previously, is_data_table() ran 8+ full-subtree XPath queries per table plus
two per-row XPath queries (`row.xpath(".//td|.//th")`), and re-walked inner
tables' cells via `itertext()` for every enclosing row.

Expected:
- Zero XPath evaluations during is_data_table().
- Leaf cells read `.text` directly without calling `itertext()`.
- Each non-leaf cell reads `itertext()` at most once (not once per enclosing row).
- Scoring results match the previous XPath implementation across edge cases and
  randomized/adversarial tables.
"""

import random

import pytest
from lxml import etree
from lxml import html as lhtml

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.table_extraction import DefaultTableExtraction

# --- previous implementation, kept here as the reference for exact equivalence ---


def _reference_is_data_table(table: etree.Element, threshold: int = 7) -> bool:
    score = 0

    has_thead = len(table.xpath(".//thead")) > 0
    has_tbody = len(table.xpath(".//tbody")) > 0
    if has_thead:
        score += 2
    if has_tbody:
        score += 1

    th_count = len(table.xpath(".//th"))
    if th_count > 0:
        score += 2
        if has_thead or table.xpath(".//tr[1]/th"):
            score += 1

    if len(table.xpath(".//table")) > 0:
        score -= 3

    role = table.get("role", "").lower()
    if role in {"presentation", "none"}:
        score -= 3

    rows = table.xpath(".//tr")
    if not rows:
        return False

    col_counts = [len(row.xpath(".//td|.//th")) for row in rows]
    if col_counts:
        avg_cols = sum(col_counts) / len(col_counts)
        variance = sum((c - avg_cols) ** 2 for c in col_counts) / len(col_counts)
        if variance < 1:
            score += 2

    if table.xpath(".//caption"):
        score += 2
    if table.get("summary"):
        score += 1

    total_text = sum(
        len("".join(cell.itertext()).strip())
        for row in rows
        for cell in row.xpath(".//td|.//th")
    )
    total_tags = sum(1 for _ in table.iterdescendants())
    text_ratio = total_text / (total_tags + 1e-5)
    if text_ratio > 20:
        score += 3
    elif text_ratio > 10:
        score += 2

    data_attrs = sum(1 for attr in table.attrib if attr.startswith("data-"))
    score += data_attrs * 0.5

    if col_counts and len(rows) >= 2:
        avg_cols = sum(col_counts) / len(col_counts)
        if avg_cols >= 2:
            score += 2

    return score >= threshold


# --- deterministic call-counting probes (fail on previous implementation) ---


_CALLS = {"xpath": 0, "itertext": 0}


class _ProbeElement(lhtml.HtmlElement):
    def xpath(self, *args, **kwargs):
        _CALLS["xpath"] += 1
        return super().xpath(*args, **kwargs)

    def itertext(self, *args, **kwargs):
        _CALLS["itertext"] += 1
        return super().itertext(*args, **kwargs)


def _probe_table(html: str) -> etree.Element:
    parser = lhtml.HTMLParser()
    parser.set_element_class_lookup(
        etree.ElementDefaultClassLookup(
            element=_ProbeElement, comment=lhtml.HtmlComment
        )
    )
    _CALLS["xpath"] = 0
    _CALLS["itertext"] = 0
    return lhtml.fromstring(html, parser=parser)


@pytest.fixture
def extractor():
    return DefaultTableExtraction()


def test_is_data_table_makes_zero_xpath_calls(extractor):
    """Single-pass traversal avoids the 8+ table XPaths and 2 per-row XPaths."""
    rows = "".join(
        f"<tr><td>r{r}c1</td><td>r{r}c2</td><td>r{r}c3</td><td>r{r}c4</td></tr>"
        for r in range(50)
    )
    table = _probe_table(
        f"<table><thead><tr><th>A</th><th>B</th><th>C</th><th>D</th></tr></thead>"
        f"<tbody>{rows}</tbody></table>"
    )
    assert extractor.is_data_table(table) is True
    assert _CALLS["xpath"] == 0


def test_is_data_table_skips_itertext_for_leaf_cells(extractor):
    """Leaf cells read `.text` directly instead of spinning up itertext()."""
    rows = "".join(
        "<tr>" + "".join(f"<td>val_{r}_{c}</td>" for c in range(10)) + "</tr>"
        for r in range(30)
    )
    table = _probe_table(f"<table><tbody>{rows}</tbody></table>")
    assert extractor.is_data_table(table) == _reference_is_data_table(
        lhtml.fromstring(f"<table><tbody>{rows}</tbody></table>")
    )
    assert _CALLS["xpath"] == 0
    assert _CALLS["itertext"] == 0


def test_is_data_table_nested_tables_read_each_nonleaf_cell_once(extractor):
    """Nested tables make zero XPath calls and read each non-leaf cell at most once."""
    depth = 8
    html = "<table><tr><td>leaf cell text</td><td>more text</td></tr></table>"
    for _ in range(depth):
        html = f"<table><tr><td>{html}</td><td>outer cell</td></tr></table>"
    table = _probe_table(html)
    expected = _reference_is_data_table(lhtml.fromstring(html))
    assert extractor.is_data_table(table) is expected
    assert _CALLS["xpath"] == 0
    # Only the 8 outer non-leaf <td> cells call itertext() once each (vs 90 on develop).
    assert _CALLS["itertext"] == depth


# --- exact equivalence on edge cases ---


EDGE_CASES = {
    "empty_table": "<table></table>",
    "comment_only": "<table><!-- comment --></table>",
    "caption_only_no_rows": "<table><caption>Only caption</caption></table>",
    "standard_data_table": (
        "<table><thead><tr><th>A</th><th>B</th></tr></thead>"
        "<tbody><tr><td>1</td><td>2</td></tr></tbody></table>"
    ),
    "role_presentation": (
        '<table role="presentation"><tr><td>A</td><td>B</td></tr>'
        "<tr><td>1</td><td>2</td></tr></table>"
    ),
    "role_none_uppercase_with_summary_and_data_attrs": (
        '<table role="NONE" summary="sum" data-a="1" data-b="2">'
        "<tr><th>X</th><td>Y</td></tr></table>"
    ),
    "comments_and_unicode_whitespace": (
        "<table><tr><!-- c --><td>  hello  <!-- mid -->  world  </td>"
        "<th>\u00a0spaced\u3000</th></tr></table>"
    ),
    "first_tr_after_div_sibling": (
        "<table><div></div><tr><th>First tr after div</th><td>val</td></tr></table>"
    ),
    "first_tr_in_second_tbody_has_th": (
        "<table><tbody><tr><td>a</td></tr></tbody>"
        "<tbody><tr><th>First tr in 2nd tbody</th></tr></tbody></table>"
    ),
    "non_leaf_cells_and_comment_only_cell": (
        "<table><tr><td><div><span>nested text</span> tail</div></td>"
        "<td><!-- only comment --></td></tr></table>"
    ),
    "nested_table_inside_td": (
        "<table><tr><td>outer<table><tr><th>inner th</th><td>inner td</td></tr>"
        "</table>tail</td></tr></table>"
    ),
    "td_wrapped_in_div_inside_tr": (
        "<table><tr><div><td>td inside div inside tr</td></div></tr>"
        "<tr><td>normal</td></tr></table>"
    ),
    "stray_th_outside_tr": "<table><th>stray th</th><tr><td>a</td></tr></table>",
    "deep_nested_tables": (
        "<table><tr><td><table><tr><td><table><tr><td>deep</td></tr>"
        "</table></td></tr></table></td></tr></table>"
    ),
    "empty_thead_tbody": "<table><thead></thead><tbody></tbody></table>",
    "empty_rows": "<table><tr></tr><tr></tr></table>",
    "irregular_column_counts": (
        "<table><tr><td>a</td><td>b</td><td>c</td></tr><tr><td>1</td></tr></table>"
    ),
    "processing_instruction_in_cell": (
        "<table><tr><td><?pi some pi?>hello<!-- c --></td></tr></table>"
    ),
    "high_text_density_single_row": (
        "<table><tr><td>" + "word " * 30 + "</td><td>" + "text " * 30 + "</td></tr></table>"
    ),
    "nested_empty_table_inside_td": (
        "<table><tr><td><table><caption>cap</caption></table>hello</td>"
        "<td>world</td></tr><tr><td>a</td><td>b</td></tr></table>"
    ),
}


@pytest.mark.parametrize("name", sorted(EDGE_CASES))
@pytest.mark.parametrize("threshold", [0, 4, 7, 10])
def test_edge_cases_match_reference(extractor, name, threshold):
    table = lhtml.fromstring(EDGE_CASES[name])
    expected = _reference_is_data_table(table, threshold=threshold)
    assert extractor.is_data_table(table, table_score_threshold=threshold) is expected


def test_xml_etree_uppercase_and_namespaced_elements_match_reference(extractor):
    """Exact lowercase unnamespaced tag matching mirrors XPath on raw XML trees."""
    xml_cases = [
        "<TABLE><TR><TD>upper</TD></TR></TABLE>",
        '<table xmlns="http://www.w3.org/1999/xhtml"><tr><td>ns</td></tr></table>',
        "<table><TR></TR><tr><th>first lowercase tr</th><td>v</td></tr></table>",
    ]
    for xml in xml_cases:
        el = etree.fromstring(xml)
        for thr in (0, 4, 7):
            assert extractor.is_data_table(
                el, table_score_threshold=thr
            ) is _reference_is_data_table(el, threshold=thr)


def test_deeply_nested_wrappers_do_not_hit_recursion_limit(extractor):
    """Iterative traversal handles deep non-table wrappers without RecursionError."""
    depth = 1200
    inner = (
        "<table>"
        + "<div>" * depth
        + "<tr><td>a</td><td>b</td></tr>"
        + "</div>" * depth
        + "</table>"
    )
    el = etree.fromstring(inner, parser=etree.XMLParser(huge_tree=True))
    assert extractor.is_data_table(el) is _reference_is_data_table(el)


# --- randomized adversarial fuzzing against the reference implementation ---


_TAGS = [
    "tr", "td", "th", "thead", "tbody", "tfoot",
    "caption", "div", "span", "a", "p", "table", "b", "br",
]
_TEXTS = [
    "", " ", "  \t\n ", "x", "hello world", "  padded text  ",
    "long descriptive cell text for density threshold testing",
    "\u00a0hi\u3000",
]


def _random_table(rng: random.Random, tag: str = "table", depth: int = 0) -> etree.Element:
    el = etree.Element(tag)
    if tag == "table":
        if rng.random() < 0.25:
            el.set("role", rng.choice(["presentation", "none", "NONE", "grid", ""]))
        if rng.random() < 0.25:
            el.set("summary", rng.choice(["", "Summary text"]))
        for k in range(rng.randint(0, 3)):
            el.set(f"data-k{k}", "v")
    if rng.random() < 0.6:
        el.text = rng.choice(_TEXTS)
    if depth < 4:
        n_children = rng.randint(0, 4 if depth < 2 else 2)
        for _ in range(n_children):
            r = rng.random()
            if r < 0.08:
                ch = etree.Comment(rng.choice(_TEXTS))
            elif r < 0.12:
                ch = etree.ProcessingInstruction("pi", "data")
            else:
                if tag == "table":
                    ctag = rng.choice(["thead", "tbody", "tr", "caption", "div", "th"])
                elif tag in ("thead", "tbody", "tfoot"):
                    ctag = rng.choice(["tr", "tr", "tr", "div"])
                elif tag == "tr":
                    ctag = rng.choice(["td", "td", "th", "div", "tr"])
                elif tag in ("td", "th"):
                    ctag = rng.choice(["span", "a", "b", "div", "table", "td"])
                else:
                    ctag = rng.choice(_TAGS)
                ch = _random_table(rng, ctag, depth + 1)
            if rng.random() < 0.4:
                ch.tail = rng.choice(_TEXTS)
            el.append(ch)
    return el


@pytest.mark.parametrize("seed", range(300))
def test_random_tables_match_reference(extractor, seed):
    rng = random.Random(seed)
    table = _random_table(rng)
    for threshold in (0, 4, 7, 10):
        expected = _reference_is_data_table(table, threshold=threshold)
        actual = extractor.is_data_table(table, table_score_threshold=threshold)
        assert actual is expected


def test_end_to_end_scrap_extracts_identical_tables():
    """End-to-end LXMLWebScrapingStrategy.scrap() keeps identical table output."""

    class _ReferenceTableExtraction(DefaultTableExtraction):
        def is_data_table(self, table: etree.Element, **kwargs) -> bool:
            threshold = kwargs.get("table_score_threshold", self.table_score_threshold)
            return _reference_is_data_table(table, threshold=threshold)

    html = """
    <html><body>
      <table role="presentation"><tr><td>Nav 1</td><td>Nav 2</td></tr></table>
      <table id="metrics" summary="Quarterly metrics">
        <caption>Q4 Results</caption>
        <thead><tr><th>Metric</th><th>Value</th></tr></thead>
        <tbody>
          <tr><td>Revenue</td><td><b>$120M</b></td></tr>
          <tr><td>Growth</td><td>24%</td></tr>
        </tbody>
      </table>
      <table><tr><td>outer<table><tr><th>K</th><th>V</th></tr><tr><td>1</td><td>2</td></tr></table></td></tr></table>
    </body></html>
    """
    scraper = LXMLWebScrapingStrategy()
    actual = scraper.scrap(
        "https://example.com/report",
        html,
        table_extraction=DefaultTableExtraction(),
    )
    expected = scraper.scrap(
        "https://example.com/report",
        html,
        table_extraction=_ReferenceTableExtraction(),
    )
    assert actual.success is True
    assert actual.cleaned_html == expected.cleaned_html
    assert actual.media.tables == expected.media.tables
    assert len(actual.media.tables) == 2
    assert actual.media.tables[0]["headers"] == ["Metric", "Value"]
    assert actual.media.tables[0]["rows"] == [["Revenue", "$120M"], ["Growth", "24%"]]
    assert actual.media.tables[0]["caption"] == "Q4 Results"
    assert actual.media.tables[1]["headers"] == ["K", "V"]
    assert actual.media.tables[1]["rows"] == [["1", "2"]]
