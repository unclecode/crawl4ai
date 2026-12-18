"""UserAgentGenerator.generate must honour browser_type (#2566).

Before the fix it ignored browser_type and picked a random browser stack, so
generate(browser_type="firefox") could return a Chrome user agent.
"""

import re

import pytest

from crawl4ai.user_agent_generator import UserAgentGenerator

# browser_type -> (browsers parse_user_agent must find, tokens the UA must end with)
EXPECTED = {
    "chrome": ({"chrome"}, r"AppleWebKit/537\.36 \(KHTML, like Gecko\) Chrome/[\d.]+ Safari/537\.36$"),
    "edge": ({"chrome", "edge"}, r"AppleWebKit/537\.36 \(KHTML, like Gecko\) Chrome/[\d.]+ Safari/537\.36 Edg/[\d.]+$"),
    "safari": ({"safari"}, r"AppleWebKit/605\.1\.15 \(KHTML, like Gecko\) Version/[\d.]+ Safari/605\.1\.15$"),
    # Desktop and Android end in Gecko/... Firefox/...; iOS Firefox is WebKit with FxiOS
    "firefox": ({"firefox"}, r"(Gecko/[\d.]+ Firefox/[\d.]+|FxiOS/[\d.]+ Mobile/\w+ Safari/605\.1\.15)$"),
}


@pytest.mark.parametrize("browser_type", EXPECTED)
def test_desktop_generate_returns_only_the_requested_browser(browser_type):
    generator = UserAgentGenerator()
    browsers, tail = EXPECTED[browser_type]

    for _ in range(50):
        ua = generator.generate(device_type="desktop", browser_type=browser_type)
        assert ua.startswith("Mozilla/5.0 (")
        assert re.search(tail, ua), ua
        assert set(generator.parse_user_agent(ua)) == browsers, ua


def test_edge_reports_the_matching_chromium_version():
    generator = UserAgentGenerator()

    for _ in range(20):
        browsers = generator.parse_user_agent(generator.generate(device_type="desktop", browser_type="edge"))
        assert browsers["chrome"] == browsers["edge"]


def test_client_hints_match_the_requested_browser():
    generator = UserAgentGenerator()

    assert '"Microsoft Edge"' in generator.generate_client_hints(generator.generate(device_type="desktop", browser_type="edge"))
    assert '"Google Chrome"' in generator.generate_client_hints(generator.generate(device_type="desktop", browser_type="chrome"))
    assert '"Safari"' in generator.generate_client_hints(generator.generate(os_type="macos", browser_type="safari"))


def test_unknown_browser_type_is_rejected():
    with pytest.raises(ValueError):
        UserAgentGenerator().generate(browser_type="opera")



# (os_type, browser_type) -> (browsers parse_user_agent must find, tokens the UA must end with)
MOBILE = {
    ("ios", "chrome"): ({"chrome"}, r"AppleWebKit/605\.1\.15 \(KHTML, like Gecko\) CriOS/[\d.]+ Mobile/15E148 Safari/604\.1$"),
    ("ios", "edge"): ({"edge"}, r"AppleWebKit/605\.1\.15 \(KHTML, like Gecko\) EdgiOS/[\d.]+ Mobile/15E148 Safari/605\.1\.15$"),
    ("android", "chrome"): ({"chrome"}, r"AppleWebKit/537\.36 \(KHTML, like Gecko\) Chrome/[\d.]+ Mobile Safari/537\.36$"),
    ("android", "edge"): ({"chrome", "edge"}, r"AppleWebKit/537\.36 \(KHTML, like Gecko\) Chrome/[\d.]+ Mobile Safari/537\.36 EdgA/[\d.]+$"),
}


@pytest.mark.parametrize("os_type, browser_type", MOBILE)
def test_mobile_chromium_browsers_use_their_own_tokens(os_type, browser_type):
    generator = UserAgentGenerator()
    browsers, tail = MOBILE[os_type, browser_type]

    for _ in range(20):
        ua = generator.generate(os_type=os_type, browser_type=browser_type)
        assert re.search(tail, ua), ua
        assert set(generator.parse_user_agent(ua)) == browsers, ua
        hints = generator.generate_client_hints(ua)
        if os_type == "ios":
            assert hints == "", ua  # WebKit on iOS sends no Sec-CH-UA
        else:
            assert ('"Microsoft Edge"' if browser_type == "edge" else '"Google Chrome"') in hints
