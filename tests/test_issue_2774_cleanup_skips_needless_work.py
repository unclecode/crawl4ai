"""
Tests for issue #2774: remove_empty_elements_fast did work that
can never change the result.

It walked every element's ancestors and copied its whole subtree text
(text_content()) before it checked for children, but only childless elements
can be removed: O(elements x depth) wasted work.

Expected: that work runs only for childless elements, and the output stays
exactly the same. The "same output" tests compare against a copy of the
previous implementation (_reference_remove_empty below).
"""

import random

import pytest
from lxml import etree
from lxml import html as lhtml

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy


@pytest.fixture
def strategy():
    return LXMLWebScrapingStrategy()


# --- the previous implementation, kept here as the reference for "same output" ---


def _reference_remove_empty(root, word_count_threshold=5):
    bypass_tags = {
        "a", "img", "br", "hr", "input", "meta", "link", "source", "track",
        "wbr", "tr", "td", "th",
    }  # fmt: skip
    for el in reversed(list(root.iterdescendants())):
        if not isinstance(el, lhtml.HtmlElement):
            continue
        if el.tag in bypass_tags:
            continue
        is_in_code_block = False
        ancestor = el.getparent()
        while ancestor is not None:
            if ancestor.tag in ("pre", "code"):
                is_in_code_block = True
                break
            ancestor = ancestor.getparent()
        if is_in_code_block:
            continue
        text_content = (el.text_content() or "").strip()
        if len(text_content.split()) < word_count_threshold and not el.getchildren():
            parent = el.getparent()
            if parent is not None:
                tail = el.tail
                if el.text and not text_content:
                    tail = " " + (tail or "")
                if tail:
                    prev = el.getprevious()
                    if prev is not None:
                        prev.tail = (prev.tail or "") + tail
                    else:
                        parent.text = (parent.text or "") + tail
                parent.remove(el)
    return root


def _serialise(root):
    return lhtml.tostring(root, encoding="unicode")


# --- probes that count the costly calls ---

_CALLS = {"getparent": 0}


class _ProbeElement(lhtml.HtmlElement):
    def getparent(self):
        _CALLS["getparent"] += 1
        return super().getparent()


def _probe_tree(html):
    parser = lhtml.HTMLParser()
    parser.set_element_class_lookup(
        etree.ElementDefaultClassLookup(
            element=_ProbeElement, comment=lhtml.HtmlComment
        )
    )
    for key in _CALLS:
        _CALLS[key] = 0
    return lhtml.fromstring(html, parser=parser)


# --- the needless work (these fail before the fix) ---


def test_text_content_is_read_only_for_childless_elements(strategy, monkeypatch):
    """text_content() copies the whole subtree text; for a parent it is wasted."""
    seen_with_children = []
    original = lhtml.HtmlMixin.text_content

    def counting_text_content(self):
        if len(self):
            seen_with_children.append(self.tag)
        return original(self)

    monkeypatch.setattr(lhtml.HtmlMixin, "text_content", counting_text_content)
    root = lhtml.fromstring(
        "<div><section><article><p>Some <b>bold</b> text</p><ul><li>one</li>"
        "<li><span></span></li></ul></article></section></div>"
    )
    strategy.remove_empty_elements_fast(root, 1)
    assert seen_with_children == []


def test_ancestor_walk_grows_with_depth_not_depth_squared(strategy):
    """The pre/code ancestor walk ran for every element of a deep chain."""
    depth = 100
    html = "<div>" * depth + "<p>leaf text here</p>" + "</div>" * depth
    root = _probe_tree(html)
    strategy.remove_empty_elements_fast(root, 1)
    assert _CALLS["getparent"] < 3 * depth, _CALLS["getparent"]


# --- the output does not change ---

EDGE_CASES = {
    "whitespace_only_span": "<p><span>Hi</span><span> </span><span>there</span></p>",
    "whitespace_only_nested": "<div><p><span>  </span></p><p>x</p></div>",
    "tail_text": "<p><span></span>after empty<b></b> and more</p>",
    "empty_first_child_with_tail": "<div><i></i>tail goes to parent text</div>",
    "empty_with_tail_after_sibling": "<div><b>kept</b><i></i>tail joins b</div>",
    "nested_empties": "<div><section><div><span></span></div></section><p>x</p></div>",
    "nested_empties_with_tails": "<div><section><div><span></span>a</div>b</section>c</div>",
    "one_word_vs_threshold": "<div><p>one</p><p>two words</p><p>three words here</p><p>four words are here</p></div>",
    "pre_code_whitespace": '<div><pre><span class="k">import</span><span class="w"> </span><span>torch</span></pre><code><span> </span></code></div>',
    "pre_nested_deep": "<div><pre><div><span><i> </i></span></div></pre></div>",
    "bypass_tags": '<div><a href="/x"></a><img src="a.png"><br><hr><input><table><tr><td></td><th></th></tr></table></div>',
    "comments_and_pis": "<div><!-- c --><p><!-- only a comment --></p><?pi x?><span></span></div>",
    "entities_and_nbsp": "<div><p>&nbsp;</p><p>&amp;</p><span>&#160;&#160;</span>t</div>",
    "attrs_kept": '<div id="d" class="c"><a href="/x" title="t">l</a><img src="i" alt="a" width="1" height="2"><td rowspan="2" colspan="3">x</td></div>',
    "attrs_mixed": '<div style="s" class="c" data-x="1" data-src="y" aria-label="z"><p onclick="f()" id="i">t</p></div>',
    "attrs_valueless": '<div><img alt src="a.png"><a href>x</a><div class>y</div><p class="" data-x>w</p><td colspan>z</td></div>',
    "attrs_only_data": '<div data-a="1" data-b=""><span data-c>t</span></div>',
    "attrs_root_only": '<div style="x" class="y">text</div>',
}


@pytest.mark.parametrize("name", sorted(EDGE_CASES))
@pytest.mark.parametrize("threshold", [1, 5])
def test_remove_empty_output_unchanged(strategy, name, threshold):
    html = "<html><body>" + EDGE_CASES[name] + "</body></html>"
    expected = _reference_remove_empty(lhtml.fromstring(html), threshold)
    actual = strategy.remove_empty_elements_fast(lhtml.fromstring(html), threshold)
    assert _serialise(actual) == _serialise(expected)


def _random_html(rng, depth=0):
    tags = [
        "div",
        "p",
        "span",
        "b",
        "i",
        "a",
        "img",
        "pre",
        "code",
        "section",
        "td",
        "br",
        "li",
        "ul",
    ]
    texts = ["", "", " ", "  ", "word", "two words", "&nbsp;", "a b c d e f", "\n\t"]
    attrs = ['class="c"', 'id="i"', 'style="s"', 'href="/h"', "alt", 'alt=""', "data-x", 'data-y="1"',
             'onclick="f()"', 'title="t"', 'aria-hidden="true"', "class"]  # fmt: skip
    parts = []
    for _ in range(rng.randint(0, 4 if depth < 6 else 0)):
        tag = rng.choice(tags)
        attr = " ".join(rng.sample(attrs, rng.randint(0, 3)))
        open_tag = f"<{tag} {attr}>" if attr else f"<{tag}>"
        if rng.random() < 0.1:
            parts.append("<!-- comment -->")
        parts.append(
            open_tag + rng.choice(texts) + _random_html(rng, depth + 1) + f"</{tag}>"
        )
        parts.append(rng.choice(texts))
    return "".join(parts)


@pytest.mark.parametrize("seed", range(200))
def test_random_trees_unchanged(strategy, seed):
    rng = random.Random(seed)
    html = "<html><body>" + _random_html(rng) + "</body></html>"
    threshold = rng.choice([1, 2, 5])
    expected = _reference_remove_empty(lhtml.fromstring(html), threshold)
    actual = strategy.remove_empty_elements_fast(lhtml.fromstring(html), threshold)
    assert _serialise(actual) == _serialise(expected)
