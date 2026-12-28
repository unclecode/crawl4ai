"""Tests for DomainFilter host extraction (userinfo/port/trailing-dot bypass)."""

import pytest

from crawl4ai.deep_crawling.filters import DomainFilter


def test_blocked_userinfo_bypass():
    f = DomainFilter(blocked_domains=["evil.com"])
    assert f.apply("https://user@evil.com/") is False


def test_blocked_trailing_dot_bypass():
    f = DomainFilter(blocked_domains=["evil.com"])
    assert f.apply("https://evil.com./") is False


def test_blocked_port_bypass():
    f = DomainFilter(blocked_domains=["evil.com"])
    assert f.apply("https://evil.com:443/") is False


def test_blocked_mixed_case():
    f = DomainFilter(blocked_domains=["evil.com"])
    assert f.apply("https://EVIL.COM/") is False


def test_blocked_subdomain():
    f = DomainFilter(blocked_domains=["evil.com"])
    assert f.apply("https://a.evil.com/") is False


def test_not_blocked_lookalike_domain():
    f = DomainFilter(blocked_domains=["evil.com"])
    assert f.apply("https://notevil.com/") is True


def test_blocked_domain_configured_with_trailing_dot():
    f = DomainFilter(blocked_domains=["evil.com."])
    assert f.apply("https://evil.com/") is False


def test_blocked_domain_configured_uppercase():
    f = DomainFilter(blocked_domains=["EVIL.COM"])
    assert f.apply("https://evil.com/") is False


def test_allowed_with_port():
    f = DomainFilter(allowed_domains=["good.com"])
    assert f.apply("https://good.com:443/") is True


def test_allowed_with_trailing_dot():
    f = DomainFilter(allowed_domains=["good.com"])
    assert f.apply("https://good.com./") is True


def test_allowed_userinfo_spoof_not_allowed():
    # Userinfo "good.com@evil.com" must not fool the allowlist into
    # treating the host as good.com; the real host is evil.com.
    f = DomainFilter(allowed_domains=["good.com"])
    assert f.apply("https://good.com@evil.com/") is False


# Chromium reads URLs by the WHATWG rules, not urlparse's: "\" is a "/" in
# http(s) URLs, IPv4 can be written in octal, hex or as one number, and
# non-ASCII dots are dots. The filter must see the host the browser will open.

@pytest.mark.parametrize("url", [
    "https://evil.com\\@trusted.com/",
    "https://evil.com\\.trusted.com/",
    "file://trusted.com/etc/passwd",
    "ftp://trusted.com/",
])
def test_allowed_not_fooled_by_parser_differences(url):
    f = DomainFilter(allowed_domains=["trusted.com"])
    assert f.apply(url) is False


@pytest.mark.parametrize("url", [
    "https://evil.com\\@trusted.com/",
    "https://evil。com/",
    "https://EVIL．COM/",
    "http://0177.0.0.1/",
    "http://0x7f.0.0.1/",
    "http://2130706433/",
    "http://127.1/",
    "http://[::ffff:127.0.0.1]/",
    "http://0251.0376.0251.0376/latest/",
])
def test_blocked_not_fooled_by_parser_differences(url):
    f = DomainFilter(blocked_domains=["evil.com", "127.0.0.1", "169.254.169.254"])
    assert f.apply(url) is False


def test_blocked_ip_configured_in_odd_form():
    f = DomainFilter(blocked_domains=["0x7f.0.0.1"])
    assert f.apply("http://127.0.0.1/") is False


def test_idna_domain_matches_its_punycode():
    f = DomainFilter(allowed_domains=["xn--bcher-kva.example"])
    assert f.apply("https://bücher.example/") is True


@pytest.mark.parametrize("url", [
    "https://trusted.com/a\\b",
    "https://docs.trusted.com/",
    "http://10.0.0.1/",
    "https://[2001:db8::1]/",
])
def test_ordinary_urls_still_match(url):
    allow = DomainFilter(allowed_domains=["trusted.com", "10.0.0.1", "2001:db8::1"])
    assert allow.apply(url) is True
