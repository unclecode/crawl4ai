import asyncio
import pytest

from crawl4ai.async_configs import BrowserConfig, UNTRUSTED_FORBIDDEN_FIELDS
from crawl4ai.browser_manager import ManagedBrowser


def test_browser_config_blood_sets_managed_mode():
    cfg = BrowserConfig(browser_type="blood", blood_path="/usr/local/bin/blood-browser")
    assert cfg.browser_type == "blood"
    assert cfg.use_managed_browser is True
    assert cfg.channel == ""
    assert cfg.chrome_channel == ""
    assert cfg.blood_path == "/usr/local/bin/blood-browser"
    assert cfg.clone().blood_path == "/usr/local/bin/blood-browser"
    assert "blood_path" in UNTRUSTED_FORBIDDEN_FIELDS["BrowserConfig"]


def test_browser_config_blood_alias_normalizes():
    cfg = BrowserConfig(browser_type="blood-browser")
    assert cfg.browser_type == "blood"
    assert cfg.use_managed_browser is True


@pytest.mark.asyncio
async def test_managed_browser_blood_resolves_path_and_args(monkeypatch):
    monkeypatch.delenv("BLOOD_BROWSER_PATH", raising=False)
    monkeypatch.setattr("crawl4ai.browser_manager.shutil.which", lambda _name: None)

    cfg_missing = BrowserConfig(browser_type="blood")
    mb_missing = ManagedBrowser(browser_type="blood", debugging_port=19222, browser_config=cfg_missing)
    with pytest.raises(RuntimeError, match="Blood Browser executable not found"):
        await mb_missing._get_browser_path()

    monkeypatch.setenv("BLOOD_BROWSER_PATH", "/opt/blood-browser")
    assert await mb_missing._get_browser_path() == "/opt/blood-browser"

    cfg_explicit = BrowserConfig(browser_type="blood", blood_path="/custom/blood-browser", debugging_port=19225)
    mb_explicit = ManagedBrowser(browser_type="blood", debugging_port=19225, browser_config=cfg_explicit)
    args = await mb_explicit._get_browser_args()
    assert args == ["/custom/blood-browser", "serve", "--cdp", "--port", "19225"]
