"""Issue #2784: PruningContentFilter drops a <form> that wraps the page content.

Bug: `form` is in `excluded_tags`, so a page whose content sits inside one <form> (ASP.NET WebForms
`<form id="aspnetForm">`, CMS page forms, help forms) gets an empty or near-empty fit_markdown.
Expected: a form that holds most of the page's text (``form_wrapper_share``, 40 % of the body
text) is scored like any other block; widget forms (search, newsletter, cart, cookie) hold far
less and are still removed before scoring, whatever headings they have.
"""

import json
import warnings

import pytest

from crawl4ai import CrawlerRunConfig
from crawl4ai.content_filter_strategy import PruningContentFilter
from crawl4ai.content_filter_strategy_lxml import PruningContentFilterLXML
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

BODY = (
    "The council approved the new harbour plan on Tuesday after a long public debate about costs, "
    "traffic and the old fish market that will move to the north pier next spring. "
)


def make(engine, **kw):
    cls = PruningContentFilter if engine == "bs4" else PruningContentFilterLXML
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return cls(**kw)


def fit(engine, html):
    return " ".join(make(engine).filter_content(html))


ENGINES = ["bs4", "lxml"]


@pytest.mark.parametrize("engine", ENGINES)
def test_control_plain_page_is_kept(engine):
    html = f"<html><body><main><h1>Harbour plan approved</h1><p>{BODY * 2}</p></main></body></html>"
    assert "north pier" in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_page_wrapped_in_a_form_keeps_its_content(engine):
    # ASP.NET WebForms: the whole page body is one <form>.
    html = (
        '<html><body><form id="aspnetForm" method="post"><div class="page">'
        f"<h1>Harbour plan approved</h1><p>{BODY * 2}</p>"
        "</div></form></body></html>"
    )
    assert "north pier" in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_form_around_main_keeps_its_content(engine):
    html = f'<html><body><form id="fmForm1"><main><p>{BODY * 2}</p></main></form></body></html>'
    assert "north pier" in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_wrapper_form_with_only_h2_and_divs_keeps_its_content(engine):
    html = (
        '<html><body><form id="aspnetForm"><div class="title">Harbour plan approved</div>'
        f"<h2>Council decision</h2><div>{BODY * 2}</div></form></body></html>"
    )
    assert "north pier" in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_form_around_article_keeps_its_content(engine):
    html = f'<html><body><form class="help--form"><article><p>{BODY * 2}</p></article></form></body></html>'
    assert "north pier" in fit(engine, html)


# Current behaviour that stays (design choice: widget forms are boilerplate).
@pytest.mark.parametrize("engine", ENGINES)
def test_search_form_without_headings_is_still_removed(engine):
    html = (
        f"<html><body><main><h1>Harbour plan approved</h1><p>{BODY * 2}</p></main>"
        '<form class="search-form"><p>Search the archive of council decisions by year, ward, '
        "committee and keyword, then sort the results by date</p></form></body></html>"
    )
    assert "Search the archive" not in fit(engine, html)


# Design choice left to the maintainers (see the issue): <header> / <aside> are removed by tag name,
# also inside an <article>. Asserted as it is now, so a change to it is a visible decision.
@pytest.mark.parametrize("engine", ENGINES)
def test_article_header_is_removed_as_now(engine):
    html = (
        "<html><body><article><header><p>Harbour desk report from the port authority press room "
        f"written by our city editor</p></header><p>{BODY * 2}</p></article></body></html>"
    )
    assert "Harbour desk report" not in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_text_in_an_excluded_child_counts_for_the_wrapper(engine):
    # The share is measured before anything is removed, so the order of excluded_tags
    # does not matter: text in a <header> inside the form still counts for the form.
    html = (
        '<html><body><form id="aspnetForm"><header><h1>Harbour plan approved</h1>'
        f"<p>{BODY}</p></header><div><p>Ferry times change on the first Monday of the month, "
        f"so check the board at the north pier.</p></div></form><main><p>{BODY}</p></main></body></html>"
    )
    assert "Ferry times" in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_widget_form_with_only_an_h2_is_still_removed(engine):
    html = (
        f"<html><body><main><h1>Harbour plan approved</h1><p>{BODY * 2}</p></main>"
        '<form class="newsletter"><h2>Get our weekly digest</h2><p>Sign up for news about the harbour, '
        "council and schools every Friday morning</p></form></body></html>"
    )
    assert "weekly digest" not in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_newsletter_modal_with_an_h1_is_still_removed(engine):
    html = (
        f"<html><body><main><h1>Harbour plan approved</h1><p>{BODY * 3}</p></main>"
        '<form class="age-gate-form"><h1>Join our weekly digest</h1><p>Sign up for news about the '
        "harbour, council and schools every Friday morning</p></form></body></html>"
    )
    assert "weekly digest" not in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_cart_drawer_with_article_cards_is_still_removed(engine):
    cards = "".join(
        f"<article><h3>Gift card {n}</h3><p>Sea salt candle with a cedar lid, price 24 dollars, "
        "free return within thirty days</p></article>"
        for n in range(2)
    )
    html = (
        f"<html><body><main><h1>Harbour plan approved</h1><p>{BODY * 4}</p></main>"
        f'<form id="sidecart">{cards}</form></body></html>'
    )
    assert "Sea salt candle" not in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_script_text_does_not_count_for_the_share(engine):
    # A form with a big inline script but little visible text is still a widget.
    html = (
        f'<html><body><main><p>{BODY * 2}</p></main><form class="s"><p>Search the archive of '
        "council decisions by year, ward, committee and keyword</p><script>var x = '"
        + "a" * 5000
        + "';</script></form></body></html>"
    )
    assert "Search the archive" not in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("share", [0, None])
def test_zero_share_turns_the_rule_off(engine, share):
    f = make(engine, form_wrapper_share=share)
    html = f'<html><body><form id="aspnetForm"><div><p>{BODY * 2}</p></div></form></body></html>'
    assert "north pier" not in " ".join(f.filter_content(html))


@pytest.mark.parametrize("engine", ENGINES)
def test_share_can_be_changed(engine):
    # The form holds about half of the body text: kept at 0.4, removed at 0.9.
    html = (
        f'<html><body><main><p>{BODY}</p></main><form id="f"><div><p>{BODY}</p>'
        "<p>Ferry times change on the first Monday of the month.</p></div></form></body></html>"
    )
    assert "Ferry times" in fit(engine, html)
    f = make(engine, form_wrapper_share=0.9)
    assert "Ferry times" not in " ".join(f.filter_content(html))


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("share", [0.4, 0.7, 0, None])
def test_share_survives_dump_and_load(engine, share):
    # Crawl4aiDockerClient sends the filter to the server through dump()/load().
    config = CrawlerRunConfig(
        markdown_generator=DefaultMarkdownGenerator(
            content_filter=make(engine, form_wrapper_share=share)
        )
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        loaded = CrawlerRunConfig.load(json.loads(json.dumps(config.dump())))
    f = loaded.markdown_generator.content_filter
    assert type(f) is type(make(engine))
    assert f.form_wrapper_share == share


@pytest.mark.parametrize("engine", ENGINES)
def test_wrapper_form_inside_nav_is_removed_with_the_nav(engine):
    html = (
        f"<html><body><main><p>{BODY}</p></main><nav><form><h1>Quick links menu</h1>"
        f"<p>{BODY}</p><p>Council, harbour, transport, schools and the weekly market calendar</p>"
        "</form></nav></body></html>"
    )
    assert "Quick links menu" not in fit(engine, html)


@pytest.mark.parametrize("engine", ENGINES)
def test_excluded_tags_without_form_still_works(engine):
    f = make(engine)
    f.excluded_tags = set(f.excluded_tags) - {"form"}
    html = f'<html><body><form id="f"><div><p>{BODY * 2}</p></div></form></body></html>'
    assert "north pier" in " ".join(f.filter_content(html))


PARITY_PAGES = [
    # Ruby text, template and script text do not count for the share (BeautifulSoup
    # gives those strings their own types); a form inside a template counts 0.
    f"<html><body><main><p>{BODY * 2}</p></main><form id=f><p>short text</p><ruby>X<rt>"
    + "WORDS " * 60
    + "</rt><rp>(x)</rp></ruby></form></body></html>",
    f"<html><body><template><form><p>{BODY}</p></form></template><form id=a><p>{BODY}</p>"
    f"<script>var a = '{BODY * 3}'</script></form>tail words<!-- {BODY} --></body></html>",
    f'<html><body><form id="aspnetForm"><h1>T</h1><p>{BODY * 2}</p><aside>side note text here</aside>tail '
    f'text</form><form class="s"><p>search box words here</p></form>after</body></html>',
    f"<html><body><div><form><main><p>{BODY}</p></main></form>between<form><h2>Sign up</h2>"
    "<p>Get the digest</p></form></div><footer>f</footer></body></html>",
    f"<html><body><form><header><h1>T</h1></header><nav><form><h1>x</h1></form></nav><p>{BODY}</p></form></body></html>",
    f"<html><body><FORM ID=aspnetForm><div class=aspNetHidden><input type=hidden name=__VIEWSTATE value=x></div>"
    f"<h1>T</h1>a<aside>x</aside>b<script>s()</script>c<p>{BODY}</p><table><tr><td><form><main>{BODY}</main>"
    "</form></td></tr></table><select><option>One</option><option>Two</option></select></FORM></body></html>",
    f"<html><body><form><article><p>{BODY}</p></article></form><form><h1>Second</h1><p>{BODY}</p></form>"
    "<p>short</p></body></html>",
]


@pytest.mark.parametrize("html", PARITY_PAGES)
def test_both_engines_give_the_same_blocks(html):
    assert make("bs4").filter_content(html) == make("lxml").filter_content(html)


@pytest.mark.parametrize("html", PARITY_PAGES)
def test_both_engines_same_blocks_with_min_word_threshold(html):
    def run(engine):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            cls = PruningContentFilter if engine == "bs4" else PruningContentFilterLXML
            return cls(min_word_threshold=5).filter_content(html)

    assert run("bs4") == run("lxml")


@pytest.mark.parametrize("engine", ENGINES)
def test_fit_markdown_of_a_form_wrapped_page_is_not_empty(engine):
    html = (
        '<html><body><form id="aspnetForm" method="post"><div class="page">'
        f"<h1>Harbour plan approved</h1><p>{BODY * 2}</p></div></form></body></html>"
    )
    md = DefaultMarkdownGenerator(content_filter=make(engine)).generate_markdown(
        input_html=html
    )
    assert "north pier" in md.fit_markdown


@pytest.mark.parametrize("engine", ENGINES)
def test_share_boundary_is_the_same_in_both_engines(engine):
    html = (
        f'<html><body><main><p>{BODY}</p></main><form id="f"><div><p>{BODY}</p>'
        "<p>Ferry times change on the first Monday of the month.</p></div></form></body></html>"
    )
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "lxml")
    share = len(soup.form.get_text(strip=True)) / len(soup.body.get_text(strip=True))
    f = make(engine, form_wrapper_share=share - 1e-9)  # just below the form's share: kept
    assert "Ferry times" in " ".join(f.filter_content(html))
    f = make(engine, form_wrapper_share=share + 1e-9)  # just above it: removed
    assert "Ferry times" not in " ".join(f.filter_content(html))
