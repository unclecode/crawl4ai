"""Tests for the charset used to fingerprint a fetched page head."""

import asyncio

import httpx
import pytest

from crawl4ai.cache_validator import CacheValidationResult, CacheValidator
from crawl4ai.utils import compute_head_fingerprint


@pytest.mark.parametrize(
    ("content_type", "body_encoding"),
    [
        ('text/html; charset="iso-8859-1"', "iso-8859-1"),
        ("text/html; charset=windows-1252", "windows-1252"),
        ("text/html; charset=UTF-8", "utf-8"),
        ("text/html", "utf-8"),
        ("text/html; charset=not-an-encoding", "utf-8"),
        ("text/html; charset=base64_codec", "utf-8"),
        ("text/html; charset=idna", "utf-8"),
        ("text/html; charset=punycode", "utf-8"),
    ],
)
@pytest.mark.parametrize("stored_etag", [None, '"cached"'])
def test_head_validation_uses_response_charset(
    content_type, body_encoding, stored_etag
):
    title = "café"

    def respond(request):
        if request.method == "HEAD":
            assert request.headers["If-None-Match"] == stored_etag
            return httpx.Response(200)
        assert request.method == "GET"
        html = f"<head><title>{title}</title></head><body>Not fingerprinted</body>"
        return httpx.Response(
            200,
            headers={"Content-Type": content_type},
            content=html.encode(body_encoding),
        )

    async def validate():
        nonlocal title
        stored = compute_head_fingerprint("<head><title>café</title></head>")
        async with CacheValidator() as validator:
            validator._client = httpx.AsyncClient(
                transport=httpx.MockTransport(respond)
            )
            same = await validator.validate(
                "https://example.test/",
                stored_etag=stored_etag,
                stored_head_fingerprint=stored,
            )
            title = "cafè"
            changed = await validator.validate(
                "https://example.test/",
                stored_etag=stored_etag,
                stored_head_fingerprint=stored,
            )

        assert same.status is CacheValidationResult.FRESH
        assert same.new_head_fingerprint == stored
        assert changed.status is CacheValidationResult.STALE
        assert changed.new_head_fingerprint == compute_head_fingerprint(
            "<head><title>cafè</title></head>"
        )

    asyncio.run(validate())


def test_head_validation_does_not_reuse_lossy_fingerprint():
    def respond(request):
        assert request.method == "GET"
        return httpx.Response(
            200,
            headers={"Content-Type": "text/html; charset=iso-8859-1"},
            content="<head><title>cafè</title></head>".encode("iso-8859-1"),
        )

    async def validate():
        # The old decoding collapsed both "café" and "cafè" into "caf�".
        stored = compute_head_fingerprint("<head><title>caf�</title></head>")
        async with CacheValidator() as validator:
            validator._client = httpx.AsyncClient(
                transport=httpx.MockTransport(respond)
            )
            result = await validator.validate(
                "https://example.test/", stored_head_fingerprint=stored
            )

        assert result.status is CacheValidationResult.STALE

    asyncio.run(validate())
