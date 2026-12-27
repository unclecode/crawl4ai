"""A slow section must not move its blocks behind later sections."""

from threading import Event

import pytest

from crawl4ai import LLMConfig
from crawl4ai.extraction_strategy import ExtractionStrategy, LLMExtractionStrategy


@pytest.mark.parametrize("use_llm", [False, True], ids=["custom", "llm"])
def test_parallel_extraction_preserves_section_and_block_order(use_llm):
    sections = ["first", "second", "third", "fourth", "last"]
    last_started = Event()

    def blocks(section):
        # The first worker must yield to other workers, without relying on sleeps.
        if section == "first":
            assert last_started.wait(timeout=5)
        elif section == "last":
            last_started.set()
        return [{"text": section}, {"text": section.upper()}]

    class CustomExtractor(ExtractionStrategy):
        def extract(self, url, html, **kwargs):
            return blocks(html)

    class LocalLLMExtractor(LLMExtractionStrategy):
        def extract(self, url, ix, html):
            return blocks(html)

    strategy = (
        LocalLLMExtractor(
            llm_config=LLMConfig(provider="openai/unused", api_token="unused"),
            chunk_token_threshold=1,
            word_token_rate=1,
            overlap_rate=0,
        )
        if use_llm
        else CustomExtractor()
    )
    result = strategy.run("https://example.com", sections)
    assert [block["text"] for block in result] == [
        value for section in sections for value in (section, section.upper())
    ]
