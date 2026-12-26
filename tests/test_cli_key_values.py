import click
import pytest

from crawl4ai.cli import parse_key_values


@pytest.mark.parametrize(
    "value, expected",
    [
        ("excluded_tags=[nav,footer]", {"excluded_tags": ["nav", "footer"]}),
        (
            'headers={"a":"1","b":{"c":"2","d":"3"}},headless=false',
            {"headers": {"a": "1", "b": {"c": "2", "d": "3"}}, "headless": False},
        ),
        ("excluded_tags=[nav],verbose=true", {"excluded_tags": ["nav"], "verbose": True}),
    ],
)
def test_commas_inside_lists_and_objects(value, expected):
    assert parse_key_values(None, None, value) == expected


def test_pair_without_equals_is_still_rejected():
    with pytest.raises(click.BadParameter):
        parse_key_values(None, None, "verbose=true,headless")
