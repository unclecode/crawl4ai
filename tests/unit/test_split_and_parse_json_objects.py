"""The LLM-extraction fallback parser must not count braces in strings.

``split_and_parse_json_objects`` segmented a reply by counting "{" and
"}" wherever they appeared. Extracted text with an unbalanced brace (a
code fragment, a template placeholder) truncated its object at that
brace and lost every following object too -- silently when the brace
was an opening one, because then nothing was reported as unparsed
either and the caller appended no error block.
"""

from crawl4ai.utils import split_and_parse_json_objects


def test_closing_brace_inside_string():
    parsed, unparsed = split_and_parse_json_objects(
        '[{"content": "closing } brace"}, {"content": "second"}]'
    )
    assert parsed == [{"content": "closing } brace"}, {"content": "second"}]
    assert unparsed == []


def test_opening_brace_inside_string():
    parsed, unparsed = split_and_parse_json_objects(
        '[{"content": "open { brace"}, {"content": "second"}]'
    )
    assert parsed == [{"content": "open { brace"}, {"content": "second"}]
    assert unparsed == []


def test_balanced_braces_and_placeholder_inside_string():
    parsed, unparsed = split_and_parse_json_objects(
        '[{"content": "a { color: red; } for {name}"}, {"content": "second"}]'
    )
    assert parsed == [
        {"content": "a { color: red; } for {name}"},
        {"content": "second"},
    ]
    assert unparsed == []


def test_escaped_quote_before_brace_inside_string():
    parsed, unparsed = split_and_parse_json_objects(
        r'[{"content": "a \"quoted\" } brace"}, {"content": "second"}]'
    )
    assert parsed == [
        {"content": 'a "quoted" } brace'},
        {"content": "second"},
    ]
    assert unparsed == []


def test_escaped_backslash_does_not_escape_closing_quote():
    # The string ends after the escaped backslash, so the } that follows
    # is structural and closes the object.
    parsed, unparsed = split_and_parse_json_objects(
        r'[{"content": "path\\"}, {"content": "second"}]'
    )
    assert parsed == [{"content": "path\\"}, {"content": "second"}]
    assert unparsed == []


def test_nested_objects_and_arrays_still_split():
    parsed, unparsed = split_and_parse_json_objects(
        '[{"a": {"nested": [1, {"b": 2}]}}, {"c": 3}]'
    )
    assert parsed == [{"a": {"nested": [1, {"b": 2}]}}, {"c": 3}]
    assert unparsed == []


def test_prose_and_stray_brace_around_objects():
    parsed, unparsed = split_and_parse_json_objects(
        'Here are the "blocks" } you asked for: [{"a": 1}, {"b": 2}] done'
    )
    assert parsed == [{"a": 1}, {"b": 2}]
    assert unparsed == []


def test_invalid_object_is_unparsed_and_following_object_survives():
    parsed, unparsed = split_and_parse_json_objects(
        '[{"a": }, {"b": 2}]'
    )
    assert parsed == [{"b": 2}]
    assert unparsed == ['{"a": }']


def test_truncated_object_is_reported_unparsed_not_dropped():
    parsed, unparsed = split_and_parse_json_objects(
        '[{"a": 1}, {"content": "cut off'
    )
    assert parsed == [{"a": 1}]
    assert unparsed == ['{"content": "cut off']


def test_empty_and_object_free_input():
    assert split_and_parse_json_objects("[]") == ([], [])
    assert split_and_parse_json_objects("no objects here") == ([], [])
