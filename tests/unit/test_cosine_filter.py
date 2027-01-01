import pytest

from crawl4ai.extraction_strategy import CosineStrategy


@pytest.mark.parametrize(
    "threshold, expected",
    [
        (0.3, ["first tie", "best"]),
        (0.9, ["best", "first tie"]),
    ],
)
def test_cosine_filter_selects_strongest_matches(threshold, expected):
    pytest.importorskip("sklearn")
    # Use fixed embeddings without downloading the encoder or tagger.
    strategy = CosineStrategy.__new__(CosineStrategy)
    strategy.sim_threshold = threshold
    vectors = {
        "query": [1, 0],
        "weak": [3, 4],
        "first tie": [4, 3],
        "second tie": [4, 3],
        "best": [1, 0],
    }
    strategy.get_embeddings = lambda texts: [vectors[text] for text in texts]

    documents = ["weak", "first tie", "second tie", "best"]
    assert (
        strategy.filter_documents_embeddings(documents, "query", at_least_k=2)
        == expected
    )
