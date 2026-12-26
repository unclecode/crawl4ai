from bs4 import BeautifulSoup

from crawl4ai.content_filter_strategy import BM25ContentFilter
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator


def test_clean_element_preserves_attributes_and_inline_spacing():
    source = (
        '<p>Read <a href="/?a=1&amp;b=2" rel="noopener noreferrer" '
        'title="&quot;A&quot; &amp; &lt;B&gt;">the guide</a> now.</p>'
    )
    paragraph = BeautifulSoup(source, "lxml").p
    assert BM25ContentFilter().clean_element(paragraph) == source


def test_bm25_preserves_literal_tags_in_html_and_markdown():
    filler = "".join(
        f"<p>Paragraph {i} is about topic{i} and nothing else, topic{i} again.</p>"
        for i in range(15)
    )
    example = (
        "<p>To make text bold in HTML, write &lt;b&gt;bold&lt;/b&gt;. "
        "Example: &lt;img src=x onerror=alert(1)&gt; and <b>real emphasis</b>.</p>"
    )
    page = f"<html><body>{filler}{example}</body></html>"
    content_filter = BM25ContentFilter(user_query="bold HTML")
    assert content_filter.filter_content(page) == [example]

    generator = DefaultMarkdownGenerator(content_filter=content_filter)
    result = generator.generate_markdown(page)
    assert example in result.fit_html
    assert "<b>bold</b>" in result.fit_markdown
    assert "<img src=x onerror=alert(1)>" in result.fit_markdown
    assert "**real emphasis**" in result.fit_markdown
