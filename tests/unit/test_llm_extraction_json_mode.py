"""Regression tests for force_json_response extraction (issue #2806).

JSON mode can only return a single JSON object, so the prompt must ask for
{"items": [...]} instead of a <blocks>-wrapped top-level list, and the
parser must unwrap the degraded shapes models produced under the old
prompt instead of silently keeping only the first record / a string.
"""

import json

from crawl4ai.extraction_strategy import (
    LLMExtractionStrategy,
    _parse_json_mode_blocks,
)

RECORDS = [
    {"name": "Copper Watering Can", "sku": "NW-1001", "price": 34.9},
    {"name": "Garden Trowel", "sku": "NW-1002", "price": 12.5},
]


def _strategy(force_json_response=True):
    strategy = object.__new__(LLMExtractionStrategy)
    strategy.instruction = "List every product with its name, SKU and price."
    strategy.extract_type = "schema"
    strategy.schema = None
    strategy.force_json_response = force_json_response
    return strategy


def test_json_mode_prompt_asks_for_items_object():
    prompt = _strategy()._build_prompt("https://example.com", "<html><body>hi</body></html>")
    assert "JSON MODE OVERRIDE" in prompt
    assert '{"items":' in prompt


def test_non_json_mode_prompt_has_no_override():
    prompt = _strategy(force_json_response=False)._build_prompt(
        "https://example.com", "<html><body>hi</body></html>"
    )
    assert "JSON MODE OVERRIDE" not in prompt


def test_parse_items_object():
    assert _parse_json_mode_blocks(json.dumps({"items": RECORDS})) == RECORDS


def test_parse_blocks_string_field():
    # The exact degraded shape from #2806: the whole list stuffed into an
    # invented string field, wrapped in <blocks> tags.
    content = json.dumps({"result": "<blocks>" + json.dumps(RECORDS) + "</blocks>"})
    assert _parse_json_mode_blocks(content) == RECORDS


def test_parse_json_list_string_field():
    content = json.dumps({"result": json.dumps(RECORDS)})
    assert _parse_json_mode_blocks(content) == RECORDS


def test_parse_single_record_object():
    assert _parse_json_mode_blocks(json.dumps(RECORDS[0])) == [RECORDS[0]]


def test_parse_plain_string_field_is_kept_as_record():
    content = json.dumps({"result": "Please find the structured data below."})
    assert _parse_json_mode_blocks(content) == [
        {"result": "Please find the structured data below."}
    ]


def test_parse_bare_list():
    assert _parse_json_mode_blocks(json.dumps(RECORDS)) == RECORDS
