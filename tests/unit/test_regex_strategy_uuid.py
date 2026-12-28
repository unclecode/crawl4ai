"""RegexExtractionStrategy.Uuid matches UUID versions 1-8 from RFC 9562.

The built-in pattern only allowed version digits 1-5, so time-ordered
UUIDv7 ids (and v6/v8) were never extracted. The example values below are
taken from RFC 9562, Appendix A and B.
"""

import pytest

from crawl4ai import RegexExtractionStrategy

UUIDS = {
    "v1": "c232ab00-9414-11ec-b3c8-9e6bdeced846",
    "v4": "919108f7-52d1-4320-9bac-f847db4148a8",
    "v6": "1ec9414c-232a-6b00-b3c8-9e6bdeced846",
    "v7": "017f22e2-79b0-7cc3-98c4-dc0c0c07398f",
    "v8": "2489e9ad-2ee2-8e00-8ec9-32d5f69181c0",
}


def _uuids(text):
    strategy = RegexExtractionStrategy(pattern=RegexExtractionStrategy.Uuid)
    return [m["value"] for m in strategy.extract("u", text)]


@pytest.mark.parametrize("version", sorted(UUIDS))
def test_uuid_versions_are_extracted(version):
    value = UUIDS[version]
    assert _uuids(f"order id: {value}.") == [value]
    assert _uuids(f"order id: {value.upper()}.") == [value.upper()]


@pytest.mark.parametrize(
    "value",
    [
        "017f22e2-79b0-0cc3-98c4-dc0c0c07398f",  # version 0
        "017f22e2-79b0-9cc3-98c4-dc0c0c07398f",  # version 9
        "017f22e2-79b0-7cc3-c8c4-dc0c0c07398f",  # variant outside RFC 9562
    ],
)
def test_invalid_version_or_variant_is_not_extracted(value):
    assert _uuids(f"id {value}") == []
