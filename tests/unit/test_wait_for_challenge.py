"""wait_for_challenge: wait on the page while a self-solving challenge runs.

A Cloudflare JS challenge checks the browser and then loads the real page in
the same tab. Returning at the first load gave the challenge page, and the
anti-bot retry only loaded it again, so a real browser that would get past it
by waiting never did.

No browser, no network: the page is a stub whose content changes.
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from crawl4ai.antibot_detector import is_self_solving_challenge
from crawl4ai.async_configs import (
    CrawlerRunConfig,
    Provenance,
    _MAX_DELAY_SECONDS,
)
from crawl4ai.async_crawler_strategy import AsyncPlaywrightCrawlerStrategy

CHALLENGE = (
    "<html><head><title>Just a moment...</title></head><body>"
    '<script src="/cdn-cgi/challenge-platform/h/g/orchestrate/chl_page/v1"></script>'
    "</body></html>"
)
REAL = "<html><body><h1>Sword of Hope II</h1><p>Game details.</p></body></html>"


# ── detector ───────────────────────────────────────────────────────────


def test_cloudflare_js_challenge_solves_itself():
    assert is_self_solving_challenge(CHALLENGE)


def test_cloudflare_challenge_form_solves_itself():
    html = (
        '<form id="challenge-form" action="/?__cf_chl_f_tk=abc" method="POST"></form>'
    )
    assert is_self_solving_challenge(html)


@pytest.mark.parametrize(
    "html",
    [
        REAL,
        "",
        None,
        # A captcha needs a human: waiting would only burn the timeout.
        '<html><script src="https://geo.captcha-delivery.com/captcha/"></script></html>',
        '<html><span class="cf-error-code">1020</span></html>',
    ],
)
def test_other_pages_are_not_waited_for(html):
    assert not is_self_solving_challenge(html)


# ── config ─────────────────────────────────────────────────────────────


def _load(params):
    return CrawlerRunConfig.load(
        {"type": "CrawlerRunConfig", "params": params}, provenance=Provenance.UNTRUSTED
    )


def test_off_by_default():
    assert CrawlerRunConfig().wait_for_challenge is None


def test_untrusted_request_may_set_it():
    assert _load({"wait_for_challenge": 10}).wait_for_challenge == 10


@pytest.mark.parametrize(
    "sent,expected",
    [(10_000, _MAX_DELAY_SECONDS), (-1, None), ("15", None), (True, None)],
)
def test_untrusted_value_is_capped(sent, expected):
    # The page is held open while waiting, like delay_before_return_html.
    assert _load({"wait_for_challenge": sent}).wait_for_challenge == expected


def test_clone_keeps_it():
    assert CrawlerRunConfig(wait_for_challenge=12).clone().wait_for_challenge == 12


# ── strategy ───────────────────────────────────────────────────────────


class _Page:
    """Shows the challenge for `polls` content() calls, then the real page."""

    def __init__(self, polls, document_status=200):
        self.main_frame = object()
        self.polls = polls
        self.document_status = document_status
        self.listeners = []
        self.url = "https://example.com/game"

    def on(self, event, callback):
        assert event == "response"
        self.listeners.append(callback)

    def remove_listener(self, event, callback):
        self.listeners.remove(callback)

    async def content(self):
        if self.polls > 0:
            self.polls -= 1
            if self.polls == 0 and self.document_status is not None:
                # The challenge navigates to the real page.
                response = SimpleNamespace(
                    status=self.document_status,
                    headers={"content-type": "text/html"},
                    frame=self.main_frame,
                    request=SimpleNamespace(resource_type="document"),
                )
                for callback in list(self.listeners):
                    callback(response)
            return CHALLENGE
        return REAL

    async def wait_for_load_state(self, state, timeout=None):
        return None


def _strategy():
    strategy = object.__new__(AsyncPlaywrightCrawlerStrategy)
    strategy.logger = MagicMock()
    return strategy


def test_real_page_is_not_waited_for():
    page = _Page(polls=0)
    assert asyncio.run(_strategy().wait_for_challenge(page, 5)) == (False, None)
    assert page.listeners == []


def test_waits_until_the_challenge_is_gone():
    page = _Page(polls=2)
    cleared, response = asyncio.run(_strategy().wait_for_challenge(page, 5))
    assert cleared
    assert response.status == 200
    assert page.listeners == []


def test_cleared_without_a_new_document():
    page = _Page(polls=2, document_status=None)
    assert asyncio.run(_strategy().wait_for_challenge(page, 5)) == (True, None)


def test_gives_up_after_the_timeout():
    page = _Page(polls=1_000)
    assert asyncio.run(_strategy().wait_for_challenge(page, 1)) == (False, None)
    assert page.listeners == []
