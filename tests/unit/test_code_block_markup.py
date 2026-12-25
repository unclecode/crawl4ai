"""Markup inside <pre> must not add Markdown marks to the code."""

import pytest

from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator


def _markdown(html, **options):
    generator = DefaultMarkdownGenerator(options=options)
    return generator.generate_markdown(html, base_url="https://example.org/")


@pytest.mark.parametrize(
    "code, expected",
    [
        # PostgreSQL docs: placeholders in a syntax summary
        ("LIMIT { <em><code>count</code></em> | ALL }", "LIMIT { count | ALL }"),
        # Go and Rust docs: linked names in a declaration
        ('func Do(r *<a href="/req">Request</a>)', "func Do(r *Request)"),
        ('Vec&lt;<a href="/g"><b>Global</b></a>&gt;', "Vec<Global>"),
        # man pages and highlighted code
        ("<b>ls</b> [<u>OPTION</u>]... [<i>FILE</i>]", "ls [OPTION]... [FILE]"),
        ("<code><strong>return</strong> x</code>", "return x"),
        ("<s>old</s> <del>older</del> <q>name</q>", "old older name"),
        ("press <kbd>q</kbd> in <tt>less</tt>", "press q in less"),
    ],
)
def test_code_block_keeps_only_text(code, expected):
    result = _markdown(f"<pre>{code}</pre>")

    assert result.raw_markdown.strip() == f"```\n{expected}\n```"
    assert result.references_markdown.strip() in ("", "## References")


def test_markup_outside_code_block_is_unchanged():
    html = '<pre><b>x</b></pre><p><em>a</em> <b>b</b> <a href="/c">c</a></p>'

    assert "_a_ **b** [c](https://example.org/c)" in _markdown(html).raw_markdown


def test_handle_code_in_pre_still_marks_code():
    html = "<pre><code>x</code> <kbd>y</kbd></pre>"

    assert "`x` `y`" in _markdown(html, handle_code_in_pre=True).raw_markdown
