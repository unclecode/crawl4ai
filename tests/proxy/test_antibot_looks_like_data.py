"""Regression tests for _looks_like_data() handling HTML fragments and XML responses."""
import importlib.util
from pathlib import Path


ANTIBOT_PATH = Path(__file__).resolve().parents[2] / "crawl4ai" / "antibot_detector.py"


def _load_antibot_module():
    spec = importlib.util.spec_from_file_location("crawl4ai_antibot_under_test", ANTIBOT_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


antibot = _load_antibot_module()


def test_html_fragment_403_and_503_are_detected_as_blocked():
    cases = [
        (403, "<head><title>403 Forbidden</title></head><body><h1>403 Forbidden</h1></body>"),
        (503, "<body><h1>Service Unavailable</h1></body>"),
        (403, "<div><h1>Forbidden</h1></div>"),
    ]
    for status, html in cases:
        assert antibot._looks_like_data(html) is False, f"expected HTML fragment: {html!r}"
        blocked, _ = antibot.is_blocked(status, html)
        assert blocked is True, f"expected HTTP {status} HTML fragment to be blocked: {html!r}"


def test_http_200_empty_and_script_only_html_fragments_are_blocked():
    for html in [
        "<div></div>",
        "<body><script>window.location='/challenge'</script></body>",
    ]:
        assert antibot._looks_like_data(html) is False
        blocked, _ = antibot.is_blocked(200, html)
        assert blocked is True, f"expected empty/script fragment to be blocked: {html!r}"


def test_plain_text_starting_with_angle_bracket_is_not_xml_data():
    assert antibot._looks_like_data("< 5 items") is False
    blocked, _ = antibot.is_blocked(200, "< 5 items")
    assert blocked is True


def test_json_browser_wrapped_json_and_xml_remain_treated_as_data():
    data_payloads = [
        (403, '{"error": "Forbidden"}'),
        (403, '[{"code": 403}]'),
        (403, '<html><body><pre>{"error": "Forbidden"}</pre></body></html>'),
        (403, '<?xml version="1.0"?><error>Forbidden</error>'),
        (200, '<rss version="2.0"><channel></channel></rss>'),
        (200, '<feed xmlns="http://www.w3.org/2005/Atom"></feed>'),
        (200, '<response><status>ok</status></response>'),
    ]
    for status, payload in data_payloads:
        assert antibot._looks_like_data(payload) is True, f"expected data payload: {payload!r}"
        blocked, _ = antibot.is_blocked(status, payload)
        assert blocked is False, f"expected data payload not to be blocked: {payload!r}"


def test_legitimate_html_fragment_with_content_is_not_blocked_on_200():
    html = "<body><h1>Welcome</h1><p>" + ("real content " * 20) + "</p></body>"
    assert antibot._looks_like_data(html) is False
    blocked, _ = antibot.is_blocked(200, html)
    assert blocked is False
