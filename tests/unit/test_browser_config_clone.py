"""BrowserConfig.clone() must keep the CDP connection settings."""

from crawl4ai.async_configs import BrowserConfig


def test_clone_preserves_cdp_connection_settings():
    config = BrowserConfig(
        cdp_url="http://localhost:9222",
        cache_cdp_connection=True,
        cdp_close_delay=5.0,
    )

    cloned = config.clone(headless=False)

    assert cloned.cache_cdp_connection is True
    assert cloned.cdp_close_delay == 5.0
    assert cloned.headless is False


def test_clone_can_override_cdp_connection_settings():
    config = BrowserConfig(cache_cdp_connection=True, cdp_close_delay=5.0)

    cloned = config.clone(cache_cdp_connection=False, cdp_close_delay=0.0)

    assert cloned.cache_cdp_connection is False
    assert cloned.cdp_close_delay == 0.0
