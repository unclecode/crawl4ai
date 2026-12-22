"""Spaces inside bold and italic text belong next to its child elements.

Only a space that touches an emphasis mark has to go, because ``** text **`` is
not bold in Markdown.
"""

import pytest

from crawl4ai.html2text import CustomHTML2Text


def _markdown(html: str) -> str:
    return CustomHTML2Text().handle(f"<p>{html}</p>").strip()


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        (
            '<strong>See <a href="https://example.com/">the docs</a></strong> first',
            "**See [the docs](https://example.com/)** first",
        ),
        ("<b>Use <code>x</code></b> here", "**Use `x`** here"),
        ("<b><code>a</code> or <code>b</code></b> here", "**`a` or `b`** here"),
        ("<em><code>name</code> is required</em>", "_`name` is required_"),
        ("<b>Logo <img src='a.png' alt='logo'></b>", "**Logo ![logo](a.png)**"),
        ("<b>one <i>two</i> three</b> four", "**one _two_ three** four"),
    ],
)
def test_space_before_and_after_a_child_element_is_kept(html, expected):
    assert _markdown(html) == expected


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        (
            "The <strong><code>display</code></strong> property",
            "The **`display`** property",
        ),
        (
            '<b><code>GET</code></b> <a href="https://example.com/">docs</a>',
            "**`GET`** [docs](https://example.com/)",
        ),
        ("<b><code>Foo</code></b>s", "**`Foo`**s"),
    ],
)
def test_text_after_emphasised_code_keeps_its_space(html, expected):
    assert _markdown(html) == expected


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<b> bold </b>text", "**bold** text"),
        ("<b><code>x</code> </b>text", "**`x`** text"),
        ("<b>one <i>two</i> three </b>four", "**one _two_ three** four"),
        (
            '<b>Note: </b><a href="https://example.com/">docs</a>',
            "**Note:** [docs](https://example.com/)",
        ),
        ("<del>old </del><b>new</b>", "~~old~~ **new**"),
    ],
)
def test_space_before_the_closing_mark_moves_after_it(html, expected):
    assert _markdown(html) == expected


def test_spaces_in_a_code_block_are_not_moved():
    html = "<pre><b>NAME    </b>VALUE\n<i>    </i>x</pre>"
    assert "**NAME    **VALUE\n_    _x" in CustomHTML2Text().handle(html)


@pytest.mark.parametrize(
    ("html", "expected"),
    [("<h2></b>Title</h2>", "## **Title"), ("<ul><li></b>item</li></ul>", "* **item")],
)
def test_stray_closing_tag_keeps_the_block_marker(html, expected):
    assert CustomHTML2Text().handle(html).strip() == expected
