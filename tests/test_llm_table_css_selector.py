"""Offline regression tests for CSS selector handling in LLMTableExtraction."""

from types import SimpleNamespace
from unittest.mock import patch

from lxml import etree
from lxml import html as lxml_html

from crawl4ai import LLMConfig, LLMTableExtraction

SAMPLE_HTML = """
<html>
  <body>
    <section id="noise" class="metadata">
      <table class="data-old">
        <tr><th>Ignored</th></tr>
        <tr><td>Old</td></tr>
      </table>
    </section>
    <section id="pricing" class="report">
      <div class="wrapper">
        <table class="data financial" data-role="metrics">
          <thead><tr><th>Plan</th><th>Price</th></tr></thead>
          <tbody><tr><td>Pro</td><td>$20</td></tr></tbody>
        </table>
      </div>
    </section>
    <section id="appendix">
      <table class="summary">
        <thead><tr><th>Note</th></tr></thead>
        <tbody><tr><td>Annual billing</td></tr></tbody>
      </table>
    </section>
  </body>
</html>
"""


def _strategy(**kwargs) -> LLMTableExtraction:
    return LLMTableExtraction(
        llm_config=LLMConfig(provider="openai/gpt-4o-mini", api_token="test-token"),
        enable_chunking=False,
        **kwargs,
    )


def _etree_root(raw_html: str = SAMPLE_HTML) -> etree._Element:
    return etree.fromstring(raw_html, etree.HTMLParser())


def test_css_selector_supports_descendant_and_child_combinators():
    strategy = _strategy()
    root = _etree_root()

    by_descendant = strategy._css_to_xpath_select(root, "#pricing table")
    assert len(by_descendant) == 1
    assert by_descendant[0].get("data-role") == "metrics"

    by_child = strategy._css_to_xpath_select(root, "#pricing > div.wrapper > table")
    assert len(by_child) == 1
    assert by_child[0].get("data-role") == "metrics"


def test_css_selector_matches_whole_class_tokens_not_substrings():
    strategy = _strategy()
    root = _etree_root()

    selected = strategy._css_to_xpath_select(root, ".data")
    assert len(selected) == 1
    assert selected[0].get("data-role") == "metrics"

    # Must not match class="metadata" or class="data-old"
    classes = [el.get("class", "") for el in selected]
    assert all("metadata" not in c and "data-old" not in c for c in classes)


def test_css_selector_supports_multi_class_attribute_and_selector_lists():
    strategy = _strategy()
    root = _etree_root()

    multi_class = strategy._css_to_xpath_select(root, "table.data.financial")
    assert len(multi_class) == 1
    assert multi_class[0].get("data-role") == "metrics"

    non_matching_multi = strategy._css_to_xpath_select(root, "table.data.nonexistent")
    assert non_matching_multi == []

    by_attr = strategy._css_to_xpath_select(root, 'table[data-role="metrics"]')
    assert len(by_attr) == 1
    assert by_attr[0].get("data-role") == "metrics"

    selector_list = strategy._css_to_xpath_select(
        root, "#pricing table, #appendix table"
    )
    assert len(selector_list) == 2
    assert [el.get("class") for el in selector_list] == ["data financial", "summary"]


def test_css_selector_works_with_lxml_html_elements_and_invalid_selector():
    strategy = _strategy()
    html_root = lxml_html.fromstring(SAMPLE_HTML)

    selected = strategy._css_to_xpath_select(html_root, 'table[data-role="metrics"]')
    assert len(selected) == 1
    assert selected[0].get("data-role") == "metrics"

    # Invalid CSS selector must return [] gracefully instead of raising
    assert strategy._css_to_xpath_select(html_root, "table[broken==selector") == []
    assert strategy._css_to_xpath_select(html_root, "   ") == []


def test_extract_tables_sends_only_css_selected_table_to_llm():
    captured_prompts = []

    def fake_completion(**kwargs):
        captured_prompts.append(kwargs["prompt_with_variables"])
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content='{"headers": ["Plan", "Price"], "rows": [["Pro", "$20"]], "metadata": {"row_count": 1, "column_count": 2}}'
                    )
                )
            ]
        )

    strategy = _strategy(css_selector='#pricing table[data-role="metrics"]')
    root = _etree_root()

    with patch(
        "crawl4ai.table_extraction.perform_completion_with_backoff",
        side_effect=fake_completion,
    ):
        tables = strategy.extract_tables(root)

    assert len(tables) == 1
    assert tables[0]["headers"] == ["Plan", "Price"]
    assert tables[0]["rows"] == [["Pro", "$20"]]
    assert len(captured_prompts) == 1
    assert "$20" in captured_prompts[0]
    assert "Ignored" not in captured_prompts[0]
    assert "Annual billing" not in captured_prompts[0]
