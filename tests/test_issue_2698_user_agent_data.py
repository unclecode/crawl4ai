"""Issue #2698: BrowserConfig loaded the random user-agent data even when not in random mode."""

from unittest.mock import patch

import pytest

from crawl4ai import BrowserConfig
from crawl4ai.user_agent_generator import DEFAULT_USER_AGENT


def _unavailable():
    raise RuntimeError("user-agent data unavailable")


@pytest.mark.parametrize("mode", ["", None])
def test_non_random_mode_skips_user_agent_data(mode):
    with patch("crawl4ai.async_configs.ValidUAGenerator", side_effect=_unavailable):
        config = BrowserConfig(headless=True, user_agent_mode=mode)
    assert config.user_agent == DEFAULT_USER_AGENT


def test_random_mode_still_uses_generator():
    with patch("crawl4ai.async_configs.ValidUAGenerator") as gen:
        gen.return_value.generate.return_value = "RandomUA/1.0"
        config = BrowserConfig(user_agent_mode="random", user_agent_generator_config={"browsers": ["Chrome"]})
    gen.return_value.generate.assert_called_once_with(browsers=["Chrome"])
    assert config.user_agent == "RandomUA/1.0"
