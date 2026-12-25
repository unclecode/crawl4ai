"""PruningContentFilter must not cut single cells out of a data table it keeps.

Every <td> was scored on its own, so short cells (`10`, `True`, an empty
default) were removed and the rest of the row moved left: the description showed
up in the "Default" column. Tables that only lay out a page are still pruned
cell by cell, otherwise their navigation cells would come back.
"""

import warnings

import pytest
from bs4 import BeautifulSoup

from crawl4ai import DefaultMarkdownGenerator
from crawl4ai.content_filter_strategy import PruningContentFilter
from crawl4ai.content_filter_strategy_lxml import PruningContentFilterLXML

# The README quick-start settings
README = dict(threshold=0.48, threshold_type="fixed", min_word_threshold=0)
INTRO = "<p>These options control how the crawler scrolls a page before it reads the content.</p>"
ARTICLE = (
    "Archimedes studied the lever, the screw and the area of the circle, and he "
    "wrote about each of them at length in letters to his friends in Alexandria."
)
NAV = "".join(
    f'<a href="/section/{n.lower()}/index.html">{n}</a><br>'
    for n in ("Home", "News", "Shop", "Help")
)


@pytest.fixture(params=[PruningContentFilter, PruningContentFilterLXML])
def engine(request):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        yield request.param


def prune(engine, body, **config):
    blocks = engine(**{**README, **config}).filter_content(
        f"<html><body><main>{INTRO}{body}</main></body></html>"
    )
    return BeautifulSoup("".join(blocks), "lxml")


def grid(table):
    return [
        [cell.get_text(strip=True) for cell in row.find_all(["td", "th"])]
        for row in table.find_all("tr")
    ]


OPTIONS = """<table>
<thead><tr><th>Parameter</th><th>Type</th><th>Default</th><th>Description</th></tr></thead>
<tbody>
<tr><td><code>scroll_count</code></td><td><code>int</code></td><td><code>10</code></td><td>Maximum number of scrolls to perform</td></tr>
<tr><td><code>selector</code></td><td><code>str</code></td><td></td><td>Element to scroll, required</td></tr>
<tr><td><code>wait</code></td><td><code>bool</code></td><td><code>True</code></td><td>Wait for new content after each scroll</td></tr>
</tbody></table>"""

DATA_TABLES = {
    "column header": OPTIONS,
    "no thead": OPTIONS.replace("<thead>", "").replace("</thead>", ""),
    "corner cell": """<table>
        <tr><td></td><th>Free</th><th>Pro</th></tr>
        <tr><th>Seats per workspace</th><td><b>1</b></td><td><b>25</b></td></tr></table>""",
    "row header": """<table>
        <tr><th colspan="2">New Zealand</th></tr>
        <tr><th>Capital city</th><td><a href="/wiki/Wellington">Wellington</a></td></tr>
        <tr><th>Calling code</th><td><i>+64</i></td></tr></table>""",
    "no header": """<table>
        <tr><td colspan="3">Accepted URL converters</td></tr>
        <tr><td><code>int</code></td><td><b>0</b></td><td>accepts integers</td></tr>
        <tr><td><code>path</code></td><td></td><td>like the default but also accepts slashes</td></tr></table>""",
    "one column": """<table><thead><tr><th>Accepted value of the scroll_behaviour option</th></tr></thead>
        <tbody><tr><td><code>1</code></td></tr><tr><td><code>automatic</code></td></tr></tbody></table>""",
    "only links": """<table><thead><tr><th>Model</th><th>Code</th></tr></thead><tbody>
        <tr><td><a href="https://example.com/m/1">A</a></td><td><a href="https://example.com/c/1">x</a></td></tr>
        <tr><td><a href="https://example.com/m/2">B</a></td><td></td></tr></tbody></table>""",
    "link lists": f"""<table><thead><tr><th>Project</th><th>Links</th></tr></thead><tbody>
        <tr><td><b>A</b></td><td>{NAV}</td></tr>
        <tr><td><b>B</b></td><td>{NAV}</td></tr></tbody></table>""",
}


@pytest.mark.parametrize("html", DATA_TABLES.values(), ids=DATA_TABLES)
@pytest.mark.parametrize("threshold_type", ["fixed", "dynamic"])
def test_data_table_keeps_every_cell(engine, html, threshold_type):
    table = prune(engine, html, threshold_type=threshold_type).table
    assert grid(table) == grid(BeautifulSoup(html, "lxml").table)


def test_fit_markdown_rows_match_raw_markdown(engine):
    generator = DefaultMarkdownGenerator(content_filter=engine(**README))
    result = generator.generate_markdown(f"<html><body>{INTRO}{OPTIONS}</body></html>")

    def rows(markdown):
        return [line for line in markdown.splitlines() if "|" in line]

    assert "| `10` |" in result.raw_markdown
    assert rows(result.fit_markdown) == rows(result.raw_markdown)


def test_cell_content_is_still_filtered(engine):
    html = OPTIONS.replace(
        "Element to scroll, required",
        '<p>Element to scroll, required</p><div><a href="/edit/selector/now">Edit</a></div>',
    )
    table = prune(engine, html).table
    assert grid(table)[2] == ["selector", "str", "", "Element to scroll, required"]


def test_col_and_empty_row_are_kept(engine):
    html = OPTIONS.replace("<table>", "<table><colgroup><col><col></colgroup>").replace(
        "</tbody>", "<tr><td></td><td></td><td></td><td></td></tr></tbody>"
    )
    table = prune(engine, html).table
    assert len(table.find_all("col")) == 2
    assert grid(table)[-1] == ["", "", "", ""]


LAYOUTS = {
    "sidebar": f"<table><tr><td>{NAV}</td><td><p>{ARTICLE}</p></td></tr></table>",
    "th banner": f"""<table><tr><th colspan="2">My Site</th></tr>
        <tr><td>{NAV}</td><td><p>{ARTICLE}</p></td></tr></table>""",
    "th over sidebar": f"""<table><tr><th>Menu</th><th>Content</th></tr>
        <tr><td>{NAV}</td><td><p>{ARTICLE}</p></td></tr></table>""",
    "logo and sidebar rows": f"""<table><tr><td><b>My Site</b></td><td>Letters</td></tr>
        <tr><td>{NAV}</td><td><p>{ARTICLE}</p></td></tr></table>""",
    "role": f"""<table role="presentation"><tr><th>Menu</th><th>Letters</th></tr>
        <tr><td>{NAV}</td><td><p>{ARTICLE}</p></td></tr>
        <tr><td></td><td><p>{ARTICLE}</p></td></tr></table>""",
    "th beside each block": f"""<table><tr><th>Menu</th><td>{NAV}</td></tr>
        <tr><th>Letters</th><td><p>{ARTICLE}</p></td></tr></table>""",
    "nested menu": f"""<table><tr><td></td><td><p>{ARTICLE}</p></td></tr>
        <tr><td><table><tr><td>{NAV}</td></tr></table></td><td><p>{ARTICLE}</p></td></tr></table>""",
}


@pytest.mark.parametrize("html", LAYOUTS.values(), ids=LAYOUTS)
def test_layout_table_still_loses_its_navigation(engine, html):
    text = prune(engine, html).get_text()
    assert "Archimedes" in text
    assert "Shop" not in text


def test_th_navigation_bar_is_not_a_column_header(engine):
    bar = "".join(
        f'<th><div><a href="/{n}/index.html">{n}</a></div></th>'
        for n in ("Home", "Shop")
    )
    html = (
        f'<table><tr>{bar}</tr><tr><td colspan="2"><p>{ARTICLE}</p></td></tr></table>'
    )
    text = prune(engine, html).get_text()
    assert "Archimedes" in text
    assert "Shop" not in text


def test_icon_and_link_rows_are_navigation(engine):
    rows = "".join(
        f'<tr><td><img src="/i.png"></td><td><a href="/{n}/index.html">{n}</a></td></tr>'
        for n in ("Home", "News", "Shop", "Help", "Contact the whole team")
    )
    assert "Shop" not in prune(engine, f"<table>{rows}</table>").get_text()


def test_table_below_threshold_is_still_removed_whole(engine):
    html = """<table class="calendar"><thead><tr><th></th><th></th></tr></thead>
        <tbody><tr><td><b>1</b></td><td></td></tr></tbody></table>"""
    assert prune(engine, html).table is None


def test_data_table_inside_layout_cell(engine):
    html = (
        f"""<table><tr><td>{NAV}</td><td><p>{ARTICLE}</p>{OPTIONS}</td></tr></table>"""
    )
    soup = prune(engine, html)
    assert "Shop" not in soup.get_text()
    assert grid(soup.table.table) == grid(BeautifulSoup(OPTIONS, "lxml").table)


def test_layout_table_inside_data_cell(engine):
    inner = f"<table><tr><td>{NAV}</td><td><p>{ARTICLE}</p></td></tr></table>"
    html = OPTIONS.replace("Element to scroll, required", inner)
    rows = prune(engine, html).table.tbody.find_all("tr", recursive=False)
    assert [len(row.find_all("td", recursive=False)) for row in rows] == [4, 4, 4]
    assert "Archimedes" in rows[1].get_text()
    assert "Shop" not in rows[1].get_text()


def test_preserved_cell_is_still_kept_whole():
    html = OPTIONS.replace(
        "Element to scroll, required",
        '<p>Element to scroll</p><div><a href="/edit/selector/now">Edit</a></div>',
    )
    with pytest.warns(DeprecationWarning):
        content_filter = PruningContentFilter(**README, preserve_tags=["td"])
    soup = BeautifulSoup("".join(content_filter.filter_content(INTRO + html)), "lxml")
    assert "Edit" in soup.table.get_text()


def test_same_input_twice_gives_the_same_output(engine):
    content_filter = engine(**README)
    html = (
        f"<html><body><main>{INTRO}{OPTIONS}{LAYOUTS['sidebar']}</main></body></html>"
    )
    first = content_filter.filter_content(html)
    assert content_filter.filter_content(html) == first
    assert content_filter.filter_content("".join(first)) == first
