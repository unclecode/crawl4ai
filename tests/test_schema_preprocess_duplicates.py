"""preprocess_html_for_schema drops repeated elements, but never an element nested in an
identical wrapper (same tag, class and text): that is the wrapper's content, not a copy of it.

A wrapper holding a single child has the child's text, so `div.wrap > div.wrap > item` used to
lose the inner element and every item in it, and generate_schema never saw the items.
"""

from crawl4ai.utils import preprocess_html_for_schema


def items(count: int) -> str:
    return "".join(
        f'<div class="wrap"><div class="pad"><div class="wrap">'
        f'<div class="item"><p class="title">Item {n}</p></div>'
        f"</div></div></div>"
        for n in range(count)
    )


def test_an_element_nested_in_an_identical_wrapper_is_kept():
    html = f"<html><body><main>{items(3)}</main></body></html>"

    cleaned = preprocess_html_for_schema(html)

    assert all(f"Item {n}" in cleaned for n in range(3))


def test_repeated_siblings_are_still_reduced_to_one():
    same = '<li class="item">Same</li>'
    html = f"<html><body><ul>{same * 5}</ul></body></html>"

    cleaned = preprocess_html_for_schema(html)

    assert cleaned.count(">Same<") == 1
