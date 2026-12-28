"""A markdown conversion error must be logged, not only written into the markdown.

The error text goes into raw_markdown and the crawl still succeeds (failed
results are kept out of the cache), so without a log line it was easy to miss.
"""

import pytest

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig
from crawl4ai.markdown_generation_strategy import CustomHTML2Text

HTML = "raw:<html><body>" + "<p>Some page text that is long enough to count.</p>" * 20 + "</body></html>"


@pytest.mark.asyncio
async def test_markdown_error_is_logged(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("controlled failure")

    async with AsyncWebCrawler(config=BrowserConfig(verbose=False)) as crawler:
        warnings = []
        monkeypatch.setattr(crawler.logger, "warning", lambda **kw: warnings.append(kw))
        monkeypatch.setattr(CustomHTML2Text, "handle", fail)

        r = await crawler.arun(HTML, config=CrawlerRunConfig(cache_mode=CacheMode.BYPASS))

    assert "Error converting HTML to markdown: controlled failure" in r.markdown.raw_markdown
    errors = [w["params"]["error"] for w in warnings if "Markdown generation failed" in w["message"]]
    assert errors == ["Error converting HTML to markdown: controlled failure"]
