import pytest
from bs4 import BeautifulSoup
from markdown_it import MarkdownIt

from crawl4ai import (
    AsyncWebCrawler,
    CacheMode,
    CrawlerRunConfig,
    DefaultMarkdownGenerator,
)
from crawl4ai.async_crawler_strategy import AsyncHTTPCrawlerStrategy
from crawl4ai.content_filter_strategy import BM25ContentFilter, PruningContentFilter
from crawl4ai.content_filter_strategy_lxml import PruningContentFilterLXML
from crawl4ai.html2text import CustomHTML2Text, HTML2Text, html2text
from crawl4ai.utils import get_content_of_website_optimized


def render(markdown):
    return BeautifulSoup(MarkdownIt("commonmark").render(markdown), "html.parser")


@pytest.mark.parametrize(
    "markup",
    [
        "<p>{}</p>",
        "<h1>{}</h1>",
        "<h2>{}</h2>",
        "<dl><dt>{}</dt><dd>A term</dd></dl>",
        "<span>{}</span>",
        '<a href="https://example.org/page">{}</a>',
        "<ul><li>{}</li></ul>",
        "<strong>{}</strong>",
    ],
)
@pytest.mark.parametrize(
    "name",
    [
        "__slots__",
        "&#95;&#x5f;slots&#95;&#x5F;",
        "__slots&lowbar;_",
    ],
)
@pytest.mark.parametrize("escape_snob", [False, True])
def test_dunder_text_renders_literally(markup, name, escape_snob):
    generator = DefaultMarkdownGenerator(options={"escape_snob": escape_snob})
    result = generator.generate_markdown(markup.format(name))
    for markdown in (result.raw_markdown, result.markdown_with_citations):
        html = render(markdown)
        assert "__slots__" in html.get_text()
        if markup.startswith("<strong>"):
            assert html.strong.get_text() == "__slots__"
        else:
            assert html.strong is None


@pytest.mark.parametrize(
    "convert", [HTML2Text().handle, CustomHTML2Text().handle, html2text]
)
def test_qualified_name_survives_conversion(convert):
    html = render(convert("<p>Match.__getitem__(g)</p>"))
    assert html.p.get_text() == "Match.__getitem__(g)"


@pytest.mark.parametrize(
    "text",
    [
        "__init__.py pkg.__init__.py",
        "__main__.py",
        "obj.__class__.__name__ in __init__.py",
        "func.__code__.co_varnames",
        "__main__.Foo",
        "pkg/__init__.py",
        "pkg/__pycache__/x",
        "__main__.__spec__",
    ],
)
def test_dunder_in_prose(text):
    result = DefaultMarkdownGenerator().generate_markdown(f"<p>{text}</p>")
    for markdown in (result.raw_markdown, result.markdown_with_citations):
        html = render(markdown)
        assert html.p.get_text() == text
        assert html.strong is None


def test_word_break_inside_dunder():
    result = DefaultMarkdownGenerator().generate_markdown("<p>__init<wbr>__.py</p>")
    assert render(result.raw_markdown).p.get_text() == "__init__.py"


def test_unmatched_backticks_before_code():
    result = DefaultMarkdownGenerator().generate_markdown("<p>Text ``` xyz `__y__`</p>")
    assert render(result.raw_markdown).code.get_text() == "__y__"


def test_bypassed_table():
    generator = DefaultMarkdownGenerator(options={"bypass_tables": True})
    result = generator.generate_markdown("<table><tr><td>__init__</td></tr></table>")
    assert render(result.raw_markdown).td.get_text(strip=True) == "__init__"
    assert (
        BeautifulSoup(result.raw_markdown, "html.parser").td.get_text(strip=True)
        == "__init__"
    )


def test_dunder_in_link():
    url = "https://example.org/pkg/__init__.py"
    result = DefaultMarkdownGenerator().generate_markdown(
        f'<a href="{url}">pkg/__init__.py</a>'
    )
    link = render(result.raw_markdown).a
    assert link["href"] == url
    assert link.get_text() == "pkg/__init__.py"


def test_optimized_html_utility():
    result = get_content_of_website_optimized(
        "https://example.org/", "<html><body><h1>__future__</h1></body></html>"
    )
    assert render(result["markdown"]).h1.get_text() == "__future__"


@pytest.mark.parametrize(
    "markup, expected",
    [
        ("<p>snake_case a__b__c</p>", "snake_case a__b__c\n"),
        ("<p>example.org/pkg/__init__.py</p>", "example.org/pkg/__init__.py\n"),
        (
            "<p>https://example.org/?a=1&amp;b=__main__</p>",
            "https://example.org/?a=1&b=__main__\n",
        ),
        ("<p>//example.org/__main__.py</p>", "//example.org/__main__.py\n"),
        (
            "<p>https://example.org/path-__slots__</p>",
            "https://example.org/path-__slots__\n",
        ),
        (
            '<a href="https://example.org/__slots__">link</a>',
            "[link](https://example.org/__slots__)\n",
        ),
        ("<p>&#95;snake_case&#95;</p>", "_snake_case_\n"),
        ("<p>See `a = __slots__`.</p>", "See `a = __slots__`.\n"),
        ("<code>&#95;_slots__</code>", "`__slots__`\n"),
        ("<pre><code>__slots__</code></pre>", "\n```\n__slots__\n```\n\n"),
        ("<strong>bold</strong>", "**bold**\n"),
    ],
)
def test_unrelated_markdown_is_unchanged(markup, expected):
    assert DefaultMarkdownGenerator().generate_markdown(markup).raw_markdown == expected


def test_streaming_and_converter_reuse():
    converter = HTML2Text(bodywidth=0)
    converter.feed("<p>&#95;_future")
    converter.feed("__</p>")
    first = converter.finish()
    second = converter.handle("<p>&#95;_future__</p>")
    assert render(first).p.get_text() == render(second).p.get_text() == "__future__"


@pytest.mark.parametrize(
    "filter_type, options",
    [
        (PruningContentFilter, {"threshold": 0, "min_word_threshold": 2}),
        (PruningContentFilterLXML, {"threshold": 0, "min_word_threshold": 2}),
        (BM25ContentFilter, {"user_query": "Python", "bm25_threshold": -1}),
    ],
)
def test_raw_and_fit_markdown_from_same_generator(filter_type, options):
    generator = DefaultMarkdownGenerator(content_filter=filter_type(**options))
    result = generator.generate_markdown(
        "<html><body><article><p>This paragraph describes the Python name __future__.</p>"
        "</article></body></html>"
    )
    assert "__future__" in result.fit_html
    assert "__future__" in render(result.raw_markdown).get_text()
    assert "__future__" in render(result.fit_markdown).get_text()


@pytest.mark.asyncio
async def test_dunder_in_crawler_markdown():
    async with AsyncWebCrawler(crawler_strategy=AsyncHTTPCrawlerStrategy()) as crawler:
        result = await crawler.arun(
            "raw:<h1>__slots__</h1>",
            config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS),
        )
    assert result.success, result.error_message
    assert render(result.markdown.raw_markdown).h1.get_text() == "__slots__"
