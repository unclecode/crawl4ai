"""Regression tests for HTML fragment classification in antibot_detector."""

import pytest

from crawl4ai.antibot_detector import _looks_like_data, is_blocked


@pytest.mark.parametrize(
    "html",
    [
        "<body><h1>403 Forbidden</h1></body>",
        "<head><title>403 Forbidden</title></head><body>Forbidden</body>",
        "<div>Service Temporarily Unavailable</div>",
        "<script>window.location='/challenge'</script>",
        "<h1>Forbidden</h1>",
        "<p>Blocked</p>",
        "< 100 plain text",
    ],
)
def test_looks_like_data_rejects_html_fragments_and_non_tags(html):
    assert _looks_like_data(html) is False


@pytest.mark.parametrize(
    "payload",
    [
        '{"error": "forbidden"}',
        "[1, 2, 3]",
        '<?xml version="1.0"?><root/>',
        '<rss version="2.0"><channel><title>Feed</title></channel></rss>',
        '<Error><Code>AccessDenied</Code></Error>',
        '<html><head></head><body><pre>{"origin": "1.2.3.4"}</pre></body></html>',
    ],
)
def test_looks_like_data_preserves_json_and_xml(payload):
    assert _looks_like_data(payload) is True


@pytest.mark.parametrize(
    "status_code,html",
    [
        (403, "<body><h1>403 Forbidden</h1></body>"),
        (403, "<head><title>403 Forbidden</title></head><body>Forbidden</body>"),
        (503, "<div>Service Temporarily Unavailable</div>"),
        (200, "<script>window.location='/challenge'</script>"),
        (200, "<div></div>"),
    ],
)
def test_is_blocked_detects_html_fragment_blocks(status_code, html):
    blocked, reason = is_blocked(status_code, html)
    assert blocked is True
    assert reason


@pytest.mark.parametrize(
    "status_code,payload",
    [
        (403, '{"error": "forbidden", "code": 403}'),
        (403, '<?xml version="1.0"?><Error><Code>AccessDenied</Code></Error>'),
        (200, '<rss version="2.0"><channel><title>OK</title></channel></rss>'),
    ],
)
def test_is_blocked_allows_json_and_xml_responses(status_code, payload):
    blocked, reason = is_blocked(status_code, payload)
    assert blocked is False
    assert reason == ""
