"""Literal HTML heading text survives CommonMark's optional closing markers."""

import asyncio

import pytest
from markdown_it import MarkdownIt

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

PARSER = MarkdownIt("commonmark")


@pytest.mark.parametrize("escape_snob", [False, True])
@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<h1>Issue #</h1>", "<h1>Issue #</h1>"),
        ("<h2>###</h2>", "<h2>###</h2>"),
        ("<h2>Issue &#35;&#x23;</h2>", "<h2>Issue ##</h2>"),
        ("<h3><em>Issue</em> ###</h3>", "<h3><em>Issue</em> ###</h3>"),
        ("<h2>C#</h2>", "<h2>C#</h2>"),
        ("<h2><code>C# ##</code></h2>", "<h2><code>C# ##</code></h2>"),
        ("<h1>Normal</h1><p>Issue ###</p>", "<h1>Normal</h1>\n<p>Issue ###</p>"),
    ],
)
def test_heading_text_renders_without_losing_literal_hashes(
    html, expected, escape_snob
):
    generator = DefaultMarkdownGenerator(options={"escape_snob": escape_snob})
    result = generator.generate_markdown(input_html=html)
    assert PARSER.render(result.raw_markdown).strip() == expected


def test_crawl_result_heading_keeps_hashes_with_links():
    async def process():
        crawler = AsyncWebCrawler()
        config = CrawlerRunConfig(
            markdown_generator=DefaultMarkdownGenerator(content_source="raw_html")
        )
        return await crawler.aprocess_html(
            url="https://example.com/docs/",
            html='<h2><a href="ch">Related issue</a> #</h2>',
            extracted_content=None,
            config=config,
            screenshot_data=None,
            pdf_data=None,
            verbose=False,
        )

    result = asyncio.run(process())
    assert PARSER.render(result.markdown.raw_markdown).strip() == (
        '<h2><a href="https://example.com/docs/ch">Related issue</a> #</h2>'
    )
    assert (
        PARSER.render(result.markdown.markdown_with_citations).strip()
        == "<h2>Related issue⟨1⟩ #</h2>"
    )
    assert "⟨1⟩ https://example.com/docs/ch:" in result.markdown.references_markdown
