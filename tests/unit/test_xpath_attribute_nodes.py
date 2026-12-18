"""XPath attribute-node selectors must retain their extracted values."""

import pytest

from crawl4ai.extraction_strategy import JsonXPathExtractionStrategy

HTML = """
<div>
  <article class="post"><h2><a href="/a" title=" First "> A </a></h2></article>
  <article class="post"><h2><a href="/b" title="Second">B</a></h2></article>
  <article class="post"><h2><span>No link</span></h2></article>
</div>
"""


def _strategy(selector, **extra):
    field = {
        "name": "url",
        "selector": selector,
        "type": "attribute",
        "attribute": "href",
        **extra,
    }
    return JsonXPathExtractionStrategy(
        {"baseSelector": "//article[@class='post']", "fields": [field]}
    )


@pytest.mark.parametrize("method", ["extract", "run"])
@pytest.mark.parametrize(
    "selector", ["./h2/a/@href", ".//a/@href", "//a/@href", ".//a"]
)
def test_xpath_attribute_field(method, selector):
    strategy = _strategy(selector, default="missing")
    result = getattr(strategy, method)("", [HTML] if method == "run" else HTML)
    assert result == [{"url": "/a"}, {"url": "/b"}, {"url": "missing"}]


def test_xpath_attribute_node_value_is_kept_verbatim():
    strategy = _strategy(".//a/@title")
    result = strategy.extract("", HTML)
    assert result == [{"url": " First "}, {"url": "Second"}]
    assert all(type(item["url"]) is str for item in result)


def test_xpath_attribute_base_field():
    schema = {
        "baseSelector": "//article[@class='post']",
        "baseFields": [
            {
                "name": "url",
                "selector": ".//a/@href",
                "type": "attribute",
                "attribute": "href",
            }
        ],
        "fields": [],
    }
    assert JsonXPathExtractionStrategy(schema).extract("", HTML) == [
        {"url": "/a"},
        {"url": "/b"},
    ]


def test_xpath_attribute_list_keeps_each_node():
    schema = {
        "baseSelector": "//div",
        "fields": [
            {
                "name": "links",
                "selector": ".//a/@href",
                "type": "list",
                "fields": [{"name": "url", "type": "attribute", "attribute": "href"}],
            }
        ],
    }
    assert JsonXPathExtractionStrategy(schema).extract("", HTML) == [
        {"links": [{"url": "/a"}, {"url": "/b"}]}
    ]


def test_xpath_attribute_regex_pipeline():
    schema = {
        "baseSelector": "//article[@class='post']",
        "fields": [
            {
                "name": "slug",
                "selector": ".//a/@href",
                "type": ["attribute", "regex"],
                "attribute": "href",
                "pattern": r"/(\w+)",
            }
        ],
    }
    assert JsonXPathExtractionStrategy(schema).extract("", HTML) == [
        {"slug": "a"},
        {"slug": "b"},
    ]
