"""User-agent generators must honor the constraints they're given (#2599)."""

import re

import pytest

from crawl4ai.user_agent_generator import OnlineUAGenerator, UserAgentGenerator

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36"
EDGE = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.0.0 Safari/537.36 Edg/118.0.2088.76"
SAFARI = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15"
ANDROID = "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Mobile Safari/537.36"


@pytest.fixture
def gen():
    return UserAgentGenerator()


def test_device_brand_is_honored_without_os_type(gen):
    for _ in range(30):
        assert "iPhone" in gen.generate(device_brand="iphone", browser_type="safari")
        assert "Pixel 6" in gen.generate(device_type="mobile", device_brand="pixel", browser_type="chrome")


@pytest.mark.parametrize("kwargs", [
    dict(device_type="tablet"),
    dict(device_type="desktop", os_type="android"),
    dict(os_type="beos"),
    dict(device_brand="nokia"),
    dict(os_type="ios", device_brand="pixel"),
])
def test_unmeetable_constraints_raise(gen, kwargs):
    with pytest.raises(ValueError):
        gen.generate(**kwargs)


@pytest.mark.parametrize("browser", ["chrome", "edge", "safari"])
def test_macos_ua_has_no_firefox_rv_token(gen, browser):
    for _ in range(30):
        ua = gen.generate(os_type="macos", browser_type=browser)
        assert "rv:" not in ua and "Mac OS X 10_15_7" in ua


def test_gecko_tokens_are_complete(gen):
    assert all(t == "Gecko/20100101" for t in gen.rendering_engines["gecko"])


@pytest.fixture
def online():
    o = OnlineUAGenerator.__new__(OnlineUAGenerator)  # skip the network fetch
    o.agents = [{"ua": ua, "pct": 10.0} for ua in (CHROME, EDGE, SAFARI, ANDROID)]
    return o


@pytest.mark.parametrize("kwargs, expected", [
    (dict(browsers=["edge"]), EDGE),
    (dict(browsers=["safari"]), SAFARI),
    (dict(browsers=["chrome"], platforms="mobile"), ANDROID),
    (dict(browsers=["safari"], platforms="desktop"), SAFARI),
    (dict(browsers=["chrome"], min_version=120), ANDROID),
    (dict(min_version=120), ANDROID),
])
def test_online_filters(online, kwargs, expected):
    assert online.generate(**kwargs)["ua"] == expected


def test_online_chrome_skips_edge(online):
    online.agents = online.agents[1:]  # Edge first
    assert online.generate(browsers=["chrome"])["ua"] == ANDROID


@pytest.mark.parametrize("os_type, platform", [
    ("windows", r"\(Windows NT 10\.0; (Win64; x64|WOW64); rv:(\d+)\.0\)"),
    ("macos", r"\(Macintosh; Intel Mac OS X 10\.15; rv:(\d+)\.0\)"),
    ("linux", r"\(X11; [^)]*; rv:(\d+)\.0\)"),
])
def test_desktop_firefox_has_matching_rv(gen, os_type, platform):
    for _ in range(30):
        ua = gen.generate(os_type=os_type, browser_type="firefox")
        m = re.fullmatch(rf"Mozilla/5\.0 {platform} Gecko/20100101 Firefox/(\d+)\.0", ua)
        assert m and m.group(m.lastindex - 1) == m.group(m.lastindex), ua


def test_android_firefox(gen):
    ua = gen.generate(os_type="android", browser_type="firefox")
    assert re.fullmatch(r"Mozilla/5\.0 \(Android \d+; Mobile; rv:(\d+)\.0\) Gecko/\1\.0 Firefox/\1\.0", ua), ua


def test_ios_firefox(gen):
    ua = gen.generate(device_brand="iphone", browser_type="firefox")
    assert "FxiOS/" in ua and "Gecko/20100101" not in ua and "rv:" not in ua, ua
    assert gen.parse_user_agent(ua) == {"firefox": ua.split("FxiOS/")[1].split(".")[0]}
    assert gen.generate_client_hints(ua) == ""


@pytest.mark.parametrize("os_type", ["windows", "macos", "linux", "android", "ios"])
@pytest.mark.parametrize("num_browsers", [1, 2, 3])
def test_no_browser_type_builds_one_real_browser(gen, os_type, num_browsers):
    # #2735: without browser_type the UA used to mix tokens from several browsers
    for _ in range(50):
        ua = gen.generate(os_type=os_type, num_browsers=num_browsers)
        for t in ("AppleWebKit/", "Gecko/", "Chrome/", "Firefox/", "Edg/", "Version/"):
            assert ua.count(t) <= 1, ua
        if os_type not in ("macos", "ios"):
            assert "Version/" not in ua and "605.1.15" not in ua, ua
        if os_type == "ios":
            assert "AppleWebKit/537.36" not in ua, ua
        if os_type == "android" and "Chrome/" in ua:
            assert "Mobile Safari/537.36" in ua, ua
        if re.search(r"Edg/|EdgA/", ua):
            assert re.search(r"Edg\w*/(\d+)", ua).group(1) == ua.split("Chrome/")[1].split(".")[0], ua
        if "Firefox/" in ua and "FxiOS" not in ua:
            assert "rv:" in ua and "AppleWebKit" not in ua, ua
