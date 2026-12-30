"""The /md and /html tools accept wait_until / delay_before_return_html.

Issue #1963: the MCP scrape tools (generated from the request schemas) had
no way to wait for JavaScript-rendered content, unlike /crawl and the CLI,
so SPA pages came back with the pre-render DOM. The fields now live on
MarkdownRequest / HTMLRequest and reach the CrawlerRunConfig each handler
builds. Defaults are unchanged, and the delay is capped at 60 seconds,
matching the ceiling untrusted CrawlerRunConfig delays already get.

TestClient, crawler stubbed: no browser or Redis needed.
"""

from types import SimpleNamespace

import pytest

from auth import create_access_token  # noqa: E402


def _bearer() -> dict:
    return {"Authorization": f"Bearer {create_access_token({'sub': 'user@x.com'}, scope='data')}"}


@pytest.fixture
def seen_html_configs(server_module, monkeypatch):
    seen = []
    fake_result = SimpleNamespace(success=True, html="<html><body>hi</body></html>")

    class _FakeCrawler:
        async def arun(self, url, config):
            seen.append(config)
            return [fake_result]

    async def fake_get_crawler(cfg):
        return _FakeCrawler()

    async def fake_release_crawler(crawler):
        pass

    monkeypatch.setattr(server_module, "get_crawler", fake_get_crawler)
    monkeypatch.setattr(server_module, "release_crawler", fake_release_crawler)
    return seen


@pytest.fixture
def seen_md_calls(server_module, monkeypatch):
    seen = []

    async def fake_handle_markdown_request(*args, **kwargs):
        seen.append(kwargs)
        return "# hi"

    monkeypatch.setattr(server_module, "handle_markdown_request", fake_handle_markdown_request)
    return seen


def test_html_endpoint_passes_wait_options(stock_client, seen_html_configs, offline_dns):
    r = stock_client.post(
        "/html",
        headers=_bearer(),
        json={
            "url": "https://example.com",
            "wait_until": "networkidle",
            "delay_before_return_html": 2,
        },
    )
    assert r.status_code == 200, r.text
    cfg = seen_html_configs[-1]
    assert cfg.wait_until == "networkidle"
    assert cfg.delay_before_return_html == 2


def test_html_endpoint_defaults_unchanged(stock_client, seen_html_configs, offline_dns):
    r = stock_client.post("/html", headers=_bearer(), json={"url": "https://example.com"})
    assert r.status_code == 200, r.text
    cfg = seen_html_configs[-1]
    assert cfg.wait_until == "domcontentloaded"
    assert cfg.delay_before_return_html == 0.1


def test_md_endpoint_passes_wait_options(stock_client, seen_md_calls):
    r = stock_client.post(
        "/md",
        headers=_bearer(),
        json={
            "url": "https://example.com",
            "wait_until": "load",
            "delay_before_return_html": 1.5,
        },
    )
    assert r.status_code == 200, r.text
    assert seen_md_calls[-1] == {
        "wait_until": "load",
        "delay_before_return_html": 1.5,
    }


def test_md_endpoint_defaults_unchanged(stock_client, seen_md_calls):
    r = stock_client.post("/md", headers=_bearer(), json={"url": "https://example.com"})
    assert r.status_code == 200, r.text
    assert seen_md_calls[-1] == {
        "wait_until": "domcontentloaded",
        "delay_before_return_html": 0.1,
    }


@pytest.mark.parametrize("endpoint", ["/md", "/html"])
@pytest.mark.parametrize(
    "payload",
    [
        {"wait_until": "network-idle"},
        {"delay_before_return_html": -1},
        {"delay_before_return_html": 61},
    ],
)
def test_wait_options_are_validated(stock_client, endpoint, payload):
    r = stock_client.post(
        endpoint,
        headers=_bearer(),
        json={"url": "https://example.com", **payload},
    )
    assert r.status_code == 422, r.text
