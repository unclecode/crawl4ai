"""Offline coverage for the optional torch path in CosineStrategy."""

from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from crawl4ai.extraction_strategy import CosineStrategy


@pytest.mark.parametrize(
    "mask, expected",
    [
        ([[1, 1, 0], [1, 1, 1]], [[2.0, 1.0], [4.0, 3.0]]),
        (None, [[4.0, 3.0], [4.0, 3.0]]),
    ],
)
def test_mean_pooling_respects_attention_mask(mask, expected):
    torch = pytest.importorskip("torch")
    # Skip the constructor so the test never downloads either model.
    strategy = CosineStrategy.__new__(CosineStrategy)
    strategy.device = torch.device("cpu")
    inputs = {"input_ids": torch.tensor([[1, 2, 0], [1, 2, 3]])}
    if mask is not None:
        inputs["attention_mask"] = torch.tensor(mask)
    strategy.tokenizer = Mock(return_value=inputs)
    hidden = torch.tensor(
        [
            [[1.0, 0.0], [3.0, 2.0], [8.0, 7.0]],
            [[1.0, 0.0], [3.0, 2.0], [8.0, 7.0]],
        ],
        dtype=torch.float16,
    )
    strategy.model = Mock(return_value=SimpleNamespace(last_hidden_state=hidden))

    embeddings = strategy.get_embeddings(["a b", "a b c"], batch_size=2)

    assert embeddings.dtype == np.float16
    np.testing.assert_allclose(embeddings, expected)
