"""DefaultTableExtraction options survive CrawlerRunConfig.dump()/load().

to_serializable_dict() inspects a class's __init__ signature to determine which
constructor arguments to serialize. Because DefaultTableExtraction.__init__ only
declared **kwargs, dump() emitted {"type": "DefaultTableExtraction", "params": {}}
and silently dropped table_score_threshold, min_rows, min_cols, and verbose on
load() (and in Crawl4aiDockerClient requests). This also reset
table_extraction.table_score_threshold back to 7 when only
CrawlerRunConfig(table_score_threshold=...) was configured.
"""

import json

import pytest
from lxml import html as lhtml

from crawl4ai import CrawlerRunConfig, DefaultTableExtraction
from crawl4ai.async_configs import Provenance

# Three tables designed to exercise table_score_threshold, min_rows, and min_cols:
# 1. Low-scoring 2x3 table (no <thead>/<th>/<caption>, short cells): scores below
#    the default threshold (7) but passes threshold=3 and min_rows=2, min_cols=3.
# 2. High-scoring 1x3 table (has <thead>/<th>, 1 data row): fails min_rows=2.
# 3. High-scoring 2x2 table (has <thead>/<th>, 2 columns): fails min_cols=3.
SAMPLE_HTML = """
<html><body>
  <table id="low-score-2x3">
    <tr><td>A1</td><td>B1</td><td>C1</td></tr>
    <tr><td>A2</td><td>B2</td><td>C2</td></tr>
  </table>
  <table id="one-row-1x3">
    <thead><tr><th>H1</th><th>H2</th><th>H3</th></tr></thead>
    <tbody><tr><td>Only row</td><td>Val</td><td>Val</td></tr></tbody>
  </table>
  <table id="narrow-2x2">
    <thead><tr><th>Col 1</th><th>Col 2</th></tr></thead>
    <tbody>
      <tr><td>Row 1 Col 1 value</td><td>Row 1 Col 2 value</td></tr>
      <tr><td>Row 2 Col 1 value</td><td>Row 2 Col 2 value</td></tr>
    </tbody>
  </table>
</body></html>
"""


def _roundtrip(config: CrawlerRunConfig, provenance: Provenance = Provenance.TRUSTED) -> CrawlerRunConfig:
    wire = json.loads(json.dumps(config.dump()))
    return CrawlerRunConfig.load(wire, provenance=provenance)


@pytest.mark.parametrize("provenance", [Provenance.TRUSTED, Provenance.UNTRUSTED])
def test_default_table_extraction_options_survive_dump_load(provenance):
    strategy = DefaultTableExtraction(
        table_score_threshold=3,
        min_rows=2,
        min_cols=3,
        verbose=True,
    )
    config = CrawlerRunConfig(table_extraction=strategy)
    loaded_config = _roundtrip(config, provenance=provenance)
    loaded = loaded_config.table_extraction

    assert isinstance(loaded, DefaultTableExtraction)
    assert loaded.table_score_threshold == 3
    assert loaded.min_rows == 2
    assert loaded.min_cols == 3
    assert loaded.verbose is True

    doc = lhtml.fromstring(SAMPLE_HTML)
    before = strategy.extract_tables(doc)
    after = loaded.extract_tables(doc)

    assert [t["metadata"].get("id") for t in before] == ["low-score-2x3"]
    assert after == before


@pytest.mark.parametrize("provenance", [Provenance.TRUSTED, Provenance.UNTRUSTED])
def test_run_config_table_score_threshold_survives_dump_load(provenance):
    config = CrawlerRunConfig(table_score_threshold=3)
    loaded = _roundtrip(config, provenance=provenance)

    assert loaded.table_score_threshold == 3
    assert isinstance(loaded.table_extraction, DefaultTableExtraction)
    assert loaded.table_extraction.table_score_threshold == 3

    doc = lhtml.fromstring(SAMPLE_HTML)
    before_ids = [t["metadata"].get("id") for t in config.table_extraction.extract_tables(doc)]
    after_ids = [t["metadata"].get("id") for t in loaded.table_extraction.extract_tables(doc)]
    assert "low-score-2x3" in before_ids
    assert after_ids == before_ids


def test_default_table_extraction_omits_defaults_when_dumped():
    dumped = CrawlerRunConfig().dump()
    assert dumped["params"]["table_extraction"] == {
        "type": "DefaultTableExtraction",
        "params": {},
    }
