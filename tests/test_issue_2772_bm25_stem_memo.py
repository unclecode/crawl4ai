"""BM25ContentFilter stems each distinct word once per filter_content() call.

Performance issue #2772: ``filter_content`` called
the Snowball stemmer for every occurrence of every word, so a page with a few
thousand distinct words ran tens of thousands of pure-Python stems.
Expected: each distinct word reaches the stemmer once per call, and the
filtered output is exactly the same as before.
"""

import pytest
from snowballstemmer import stemmer

from crawl4ai.content_filter_strategy import BM25ContentFilter


class CountingStemmer:
    """Delegates to a real Snowball stemmer and records every word it stems."""

    def __init__(self, language="english"):
        self._real = stemmer(language)
        self.words = []

    def stemWord(self, word):
        self.words.append(word)
        return self._real.stemWord(word)

    def stemWords(self, words):
        return [self.stemWord(word) for word in words]


FILLER = [
    "Gardeners plant tulips and roses in spring gardens.",
    "The ocean tides follow the moon over many months.",
    "Bakers knead dough before baking fresh bread loaves.",
    "Mountain climbers carry ropes, helmets and warm jackets.",
    "Old libraries keep rare maps inside wooden cabinets.",
    "Painters mix colours on wide palettes every morning.",
]


def _page(hits):
    return (
        "<html><body>"
        + "".join(f"<p>{text}</p>" for text in FILLER)
        + "".join(f"<p>{text}</p>" for text in hits)
        + "</body></html>"
    )


REPEATED_HTML = _page(
    [
        "The runners were running and running again; runners run daily, running fast.",
        "Running shoes help runners when running long races.",
    ]
)


def _counting_filter(query, **kwargs):
    content_filter = BM25ContentFilter(user_query=query, **kwargs)
    content_filter.stemmer = CountingStemmer(kwargs.get("language", "english"))
    return content_filter


def test_repeated_corpus_word_is_stemmed_once():
    content_filter = _counting_filter("running runners")
    content_filter.filter_content(REPEATED_HTML)
    assert content_filter.stemmer.words.count("running") == 1


def test_every_word_reaches_the_stemmer_at_most_once_per_call():
    content_filter = _counting_filter("running runners")
    content_filter.filter_content(REPEATED_HTML)
    words = content_filter.stemmer.words
    assert len(words) == len(set(words))


def test_query_word_seen_in_corpus_is_not_stemmed_again():
    # "runners" is in the query and in the corpus: one stem serves both.
    content_filter = _counting_filter("runners")
    content_filter.filter_content(REPEATED_HTML)
    assert content_filter.stemmer.words.count("runners") == 1


def test_memo_does_not_outlive_the_call():
    # A second call stems again (no state kept on the filter or the module),
    # so a stemmer swapped in between calls is the one that is used.
    content_filter = _counting_filter("running runners")
    content_filter.filter_content(REPEATED_HTML)
    content_filter.stemmer = CountingStemmer()
    content_filter.filter_content(REPEATED_HTML)
    assert "running" in content_filter.stemmer.words


def test_cjk_tokens_still_skip_the_stemmer():
    content_filter = _counting_filter("爬虫 crawling")
    content_filter.filter_content(_page(["网页爬虫 crawlers crawled crawling"]))
    assert not any(
        "爬" in word or "网" in word for word in content_filter.stemmer.words
    )


def test_no_stemming_mode_never_stems():
    content_filter = BM25ContentFilter(user_query="caching", use_stemming=False)
    assert content_filter.stemmer is None
    assert content_filter.filter_content(
        _page(["Caching cached caches in the cache layer."])
    ) == ["<p>Caching cached caches in the cache layer.</p>"]


# Outputs captured on upstream/develop 6aed6423 before the change: the memo must
# not change what the filter returns.
SAME_OUTPUT_CASES = {
    "repeated": (
        REPEATED_HTML,
        "running runners",
        {},
        [
            "<p>The runners were running and running again; runners run daily, running fast.</p>",
            "<p>Running shoes help runners when running long races.</p>",
        ],
    ),
    "cjk_mixed": (
        _page(
            [
                "Crawling pages with crawlers: 爬虫抓取网页内容并且爬虫解析网页。 crawling again.",
                "网页爬虫 crawlers crawled crawling",
            ]
        ),
        "爬虫 crawling",
        {},
        [
            "<p>Crawling pages with crawlers: 爬虫抓取网页内容并且爬虫解析网页。 crawling again.</p>",
            "<p>网页爬虫 crawlers crawled crawling</p>",
        ],
    ),
    "no_stem": (
        _page(
            [
                "Caching cached caches in the cache layer, caching again and caching more.",
                "The caching layer keeps cached pages.",
            ]
        ),
        "caching",
        {"use_stemming": False},
        [
            "<p>Caching cached caches in the cache layer, caching again and caching more.</p>",
            "<p>The caching layer keeps cached pages.</p>",
        ],
    ),
    "german": (
        "<body><p>Die Häuser und das Haus, häusliche Hausarbeit im Hause.</p>"
        "<p>Katzen schlafen gern.</p><p>Häuser Häuser Häusern</p></body>",
        "Häuser",
        {"language": "german", "bm25_threshold": 0.1},
        ["<p>Häuser Häuser Häusern</p>"],
    ),
    "headings": (
        "<body>"
        + "".join(f"<p>{text}</p>" for text in FILLER)
        + "<h1>Markdown generation</h1><h2>Markdown filters</h2>"
        "<p>Filters filter filtered markdown, markdown generators generate markdown.</p>"
        "<blockquote>Generating markdown with filtering.</blockquote></body>",
        "markdown filters",
        {"bm25_threshold": 0.5},
        [
            "<h1>Markdown generation</h1>",
            "<h2>Markdown filters</h2>",
            "<p>Filters filter filtered markdown, markdown generators generate markdown.</p>",
            "<blockquote>Generating markdown with filtering.</blockquote>",
        ],
    ),
}


@pytest.mark.parametrize("case", sorted(SAME_OUTPUT_CASES))
def test_output_is_unchanged(case):
    html, query, kwargs, expected = SAME_OUTPUT_CASES[case]
    assert (
        BM25ContentFilter(user_query=query, **kwargs).filter_content(html) == expected
    )


def test_reused_filter_gives_the_same_output_twice():
    content_filter = BM25ContentFilter(user_query="running runners")
    first = content_filter.filter_content(REPEATED_HTML)
    assert content_filter.filter_content(REPEATED_HTML) == first
