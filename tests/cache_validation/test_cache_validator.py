"""Unit tests for CacheValidator response charset decoding."""

import httpx
import pytest

from crawl4ai.cache_validator import CacheValidationResult, CacheValidator
from crawl4ai.utils import compute_head_fingerprint


@pytest.mark.asyncio
async def test_fetch_head_uses_response_charset_for_latin1():
    """Latin-1 titles differing only in non-ASCII bytes produce distinct fingerprints."""
    stored_fingerprint = None
    heads = []

    for title in ("café", "cafè"):
        html = f"<head><title>{title}</title></head>"
        payload = html.encode("iso-8859-1")

        def respond(request, body=payload):
            return httpx.Response(
                200,
                headers={"Content-Type": "text/html; charset=iso-8859-1"},
                content=body,
            )

        async with CacheValidator() as validator:
            validator._client = httpx.AsyncClient(
                transport=httpx.MockTransport(respond)
            )
            head, _, _ = await validator._fetch_head("https://example.test/")
            heads.append(head)
            if stored_fingerprint is not None:
                result = await validator.validate(
                    "https://example.test/",
                    stored_head_fingerprint=stored_fingerprint,
                )
                assert result.status == CacheValidationResult.STALE
            stored_fingerprint = compute_head_fingerprint(head)

    assert heads == [
        "<head><title>café</title></head>",
        "<head><title>cafè</title></head>",
    ]
    assert compute_head_fingerprint(heads[0]) != compute_head_fingerprint(heads[1])


@pytest.mark.asyncio
async def test_fetch_head_falls_back_to_utf8_when_charset_missing_or_unknown():
    """Missing or unknown Content-Type charset falls back to UTF-8 decoding."""
    html = "<head><title>café</title></head>"
    payload = html.encode("utf-8")

    for content_type in ("text/html", "text/html; charset=nonexistent-encoding"):
        def respond(request, ct=content_type):
            return httpx.Response(
                200,
                headers={"Content-Type": ct},
                content=payload,
            )

        async with CacheValidator() as validator:
            validator._client = httpx.AsyncClient(
                transport=httpx.MockTransport(respond)
            )
            head, _, _ = await validator._fetch_head("https://example.test/")
            assert head == html
