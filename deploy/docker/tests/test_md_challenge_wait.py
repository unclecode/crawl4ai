"""/md waits on self-solving challenges for crawler.challenge_wait_sec.

/md takes no crawler config from the request, so without a server setting it
returned every Cloudflare JS challenge page as a 502, even when the browser
would have got past it by waiting a few seconds.

TestClient, crawler stubbed: no browser or Redis needed.
"""

import copy
from types import SimpleNamespace

import pytest


@pytest.fixture
def md(stock_client, monkeypatch):
    import api
    import crawler_pool
    import utils
    from auth import create_access_token

    seen = []
    result = SimpleNamespace(
        success=True,
        markdown=SimpleNamespace(raw_markdown="# page", fit_markdown="# page"),
    )

    class _Crawler:
        async def arun(self, url, config):
            seen.append(config)
            return result

    async def get_crawler(cfg):
        return _Crawler()

    async def release_crawler(crawler):
        return None

    monkeypatch.setattr(api, "validate_url_destination", lambda url: None)
    monkeypatch.setattr(crawler_pool, "get_crawler", get_crawler)
    monkeypatch.setattr(crawler_pool, "release_crawler", release_crawler)
    real_config = utils.load_config()

    def call(challenge_wait_sec="unset"):
        cfg = copy.deepcopy(real_config)
        if challenge_wait_sec == "unset":
            cfg["crawler"].pop("challenge_wait_sec", None)
        else:
            cfg["crawler"]["challenge_wait_sec"] = challenge_wait_sec
        monkeypatch.setattr(utils, "load_config", lambda: cfg)
        token = create_access_token({"sub": "test@example.com"})
        response = stock_client.post(
            "/md",
            json={"url": "https://example.com", "f": "raw"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 200, response.text
        return seen[-1]

    return call


def test_shipped_config_waits(md, effective_config):
    expected = effective_config["crawler"]["challenge_wait_sec"]
    assert expected
    assert md(expected).wait_for_challenge == expected


def test_missing_setting_defaults_to_15s(md):
    assert md().wait_for_challenge == 15


def test_zero_disables(md):
    assert md(0).wait_for_challenge is None
