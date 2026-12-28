"""The package must not send crawl targets to the retired crawl4ai.uccode.io service.

Report 2026-11 (legacy-cloud-strategy-plain-http): legacy CloudCrawlerStrategy
posted every target URL to http://crawl4ai.uccode.io/crawl over plain HTTP and
used the reply HTML as page content. The service is gone; a lapsed domain would
receive every URL. Source scan, because crawl4ai.legacy does not import.
"""

from pathlib import Path

import crawl4ai


def test_no_reference_to_retired_cloud_endpoint():
    root = Path(crawl4ai.__file__).parent
    hits = [str(p.relative_to(root)) for p in root.rglob("*.py")
            if "crawl4ai.uccode.io" in p.read_text(encoding="utf-8", errors="ignore")]
    assert hits == []
