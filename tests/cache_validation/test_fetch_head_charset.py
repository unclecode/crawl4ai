"""CacheValidator must decode the head with the declared charset (#2651).

Latin-1 title bytes decoded as UTF-8 both become U+FFFD, so a changed title
produced the same fingerprint and the cache validated as fresh.
"""

import asyncio

import httpx

from crawl4ai.cache_validator import CacheValidator
from crawl4ai.utils import compute_head_fingerprint


def _fetch_head(title: str, charset: str = "iso-8859-1"):
    try:
        body = f"<head><title>{title}</title></head>".encode(charset)
    except LookupError:
        body = f"<head><title>{title}</title></head>".encode("utf-8")

    def respond(request):
        return httpx.Response(
            200,
            content=body,
            headers={"content-type": f"text/html; charset={charset}"},
        )

    async def run():
        validator = CacheValidator()
        validator._client = httpx.AsyncClient(
            transport=httpx.MockTransport(respond)
        )
        try:
            head, _, _ = await validator._fetch_head("https://example.com/")
            return head
        finally:
            await validator.close()

    return asyncio.run(run())


def test_latin1_title_is_decoded_with_declared_charset():
    assert "café" in _fetch_head("café")


def test_changed_latin1_title_changes_fingerprint():
    first = compute_head_fingerprint(_fetch_head("café"))
    second = compute_head_fingerprint(_fetch_head("cafè"))
    assert first != second


def test_unknown_charset_falls_back_to_utf8():
    assert "hello" in _fetch_head("hello", charset="not-a-real-charset")
