"""
Tests for a preserved tag that is never closed (issue #2764).

Bug: with the html2text option ``preserve_tags``, ``CustomHTML2Text.handle_tag``
buffers a preserved tag from its start tag and writes the buffer out only on
the matching end tag. When that end tag never comes (an implicitly closed
``<p>`` or ``<li>``, or cut-off HTML), the buffer is never written, and
everything after the start tag is missing from ``raw_markdown``.
Expected: the rest of the document stays in the output.
"""

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from crawl4ai import AsyncWebCrawler, CacheMode, CrawlerRunConfig
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.html2text import CustomHTML2Text
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator


def md(html, tags):
    generator = DefaultMarkdownGenerator(options={"preserve_tags": tags})
    return generator.generate_markdown(html).raw_markdown


def test_closed_preserved_tag_unchanged():
    # Control: a normal, closed preserved block.
    out = md("<h1>Title</h1><div><b>Kept</b></div><p>After</p>", ["div"])
    assert out.strip().splitlines() == [
        "# Title",
        "",
        "<div><b>Kept</b></div>",
        "",
        "After",
    ]


def test_closed_pre_and_code_unchanged():
    # Control: closed preserved pre/code, as in the content scraper tests.
    out = md("<p>Intro</p><pre><code>x = 1</code></pre><p>After</p>", ["pre", "code"])
    assert out == "Intro\n\n<pre>x = 1</pre>\n\nAfter\n"


def test_nested_list_inside_preserved_li_unchanged():
    # Control: a real nested list is not an implicit close.
    out = md("<ul><li>a<ul><li>b</li></ul></li></ul><p>Tail</p>", ["li"])
    assert out == "\n<li>a<ul>b</ul></li>\n\n\nTail\n"


@pytest.mark.parametrize(
    "html, tags, expected",
    [
        # The HTML ends inside the preserved tag (cut-off download).
        (
            "<h1>Title</h1><p>Intro</p><div>Kept text",
            ["div"],
            "# Title\nIntro\n\n<div>Kept text\n\n",
        ),
        # A void element inside the unclosed block keeps its original tag text.
        (
            "<p>Intro</p><div>Unclosed <img src='a.png'> more",
            ["div"],
            "Intro\n\n<div>Unclosed <img src='a.png'> more\n\n",
        ),
    ],
)
def test_cut_off_preserved_tag_keeps_rest(html, tags, expected):
    assert md(html, tags) == expected


@pytest.mark.parametrize(
    "html, tags, texts",
    [
        # <li> is closed by the next <li>, never by </li>.
        (
            "<ul><li>One<li>Two</ul><h2>Next</h2><p>Tail text</p>",
            ["li"],
            ["One", "Two", "Next", "Tail text"],
        ),
        # <p> is closed by the next <p>.
        (
            "<p>First<p>Second</p><h2>Next</h2><p>Tail text</p>",
            ["p"],
            ["First", "Second", "Next", "Tail text"],
        ),
        # Nested preserved tags: the inner one closes, the outer one never does.
        ("<p>Intro</p><div><div>inner</div> tail", ["div"], ["Intro", "inner", "tail"]),
    ],
)
def test_unclosed_preserved_tag_keeps_rest(html, tags, texts):
    # Only presence and order: how nested same-name tags are written is a
    # separate case.
    out = md(html, tags)
    positions = [out.find(t) for t in texts]
    assert -1 not in positions, out
    assert positions == sorted(positions), out


class _WholeDocumentFilter:
    """A content filter stub that keeps a fixed, well-formed chunk."""

    def filter_content(self, html):
        return ["<p>Filtered text</p>"]


def test_fit_markdown_not_swallowed_by_open_block():
    # fit_markdown is made by the same converter right after raw_markdown.
    generator = DefaultMarkdownGenerator(
        options={"preserve_tags": ["li"]}, content_filter=_WholeDocumentFilter()
    )
    result = generator.generate_markdown("<p>Intro</p><ul><li>Kept text")
    assert result.fit_markdown.strip() == "Filtered text"
    assert "Kept text" in result.raw_markdown


def test_reused_converter_does_not_carry_open_block():
    # An open block must not swallow the next document on the same instance.
    h = CustomHTML2Text()
    h.update_params(preserve_tags=["div"], body_width=0)
    assert h.handle("<div>first") == "\n<div>first\n\n"
    assert h.handle("<p>second</p>") == "second\n"


BODY = (
    "<html><body><h1>Shop</h1>"
    "<p>" + "Intro text for the page. " * 15 + "</p>"
    "<ul><li>Apples<li>Pears</ul>"
    "<h2>Delivery</h2><p>Tail text about delivery.</p>"
    "</body></html>"
).encode()


@pytest.fixture
def site():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(BODY)))
            self.end_headers()
            self.wfile.write(BODY)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/page"
    server.shutdown()
    server.server_close()


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["cleaned_html", "raw_html"])
async def test_crawler_keeps_text_after_unclosed_preserved_tag(site, source):
    # Real crawl (HTTP strategy, no browser) against a local server.
    # cleaned_html is rebuilt by the scraper, so its tags are closed: control.
    # raw_html is the server's HTML as sent: the <li> stays unclosed.
    gen = DefaultMarkdownGenerator(
        options={"preserve_tags": ["li"]}, content_source=source
    )
    config = CrawlerRunConfig(markdown_generator=gen, cache_mode=CacheMode.BYPASS)
    async with AsyncWebCrawler(crawler_strategy=AsyncHTTPCrawlerStrategy()) as crawler:
        result = await crawler.arun(site, config=config)
    assert result.success
    out = result.markdown.raw_markdown
    assert "Pears" in out
    assert "Tail text about delivery." in out
