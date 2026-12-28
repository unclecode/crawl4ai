"""Conditional revalidation must preserve the cache on transient HTTP errors."""

import httpx
import pytest

from crawl4ai.cache_validator import CacheValidationResult, CacheValidator
from crawl4ai.utils import compute_head_fingerprint


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [429, 500, 502, 503, 504])
@pytest.mark.parametrize("with_fingerprint", [False, True])
async def test_transient_head_error_uses_cached_fallback(status_code, with_fingerprint):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(status_code, headers={"ETag": '"error-page"'})

    async with CacheValidator() as validator:
        validator._client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        result = await validator.validate(
            "https://example.test/page",
            stored_etag='"cached-page"',
            stored_head_fingerprint=(
                compute_head_fingerprint("<head><title>Cached</title></head>")
                if with_fingerprint
                else None
            ),
        )

    assert result.status == CacheValidationResult.ERROR
    assert str(status_code) in result.reason
    assert result.new_etag is None
    assert [request.method for request in requests] == ["HEAD"]
    assert requests[0].headers["If-None-Match"] == '"cached-page"'


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "status_code, expected",
    [
        (200, CacheValidationResult.STALE),
        (304, CacheValidationResult.FRESH),
        (404, CacheValidationResult.STALE),
    ],
)
async def test_non_transient_head_results(status_code, expected):
    def respond(request):
        return httpx.Response(status_code)

    async with CacheValidator() as validator:
        validator._client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        result = await validator.validate(
            "https://example.test/page", stored_etag='"cached-page"'
        )

    assert result.status == expected


@pytest.mark.asyncio
async def test_successful_head_still_compares_fingerprints():
    head = "<head><title>Cached</title></head>"
    requests = []

    def respond(request):
        requests.append(request.method)
        return httpx.Response(200, text=head, headers={"ETag": '"new-page"'})

    async with CacheValidator() as validator:
        validator._client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        result = await validator.validate(
            "https://example.test/page",
            stored_etag='"cached-page"',
            stored_head_fingerprint=compute_head_fingerprint(head),
        )

    assert result.status == CacheValidationResult.FRESH
    assert result.new_etag == '"new-page"'
    assert requests == ["HEAD", "GET"]
