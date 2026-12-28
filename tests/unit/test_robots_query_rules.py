"""Unit tests for robots.txt rules ending in a bare '?' (e.g. 'Disallow: /*?').

urllib drops the trailing '?', which the wildcard patch in crawl4ai.utils turns
into the regex '^/.*' - disallowing the whole site. _preserve_bare_query rewrites
the rule to the equivalent '/*?*', which survives the round trip.
"""

import asyncio
import random
import re
import sys
import subprocess

import pytest

from crawl4ai.utils import _STDLIB_ROBOTS_RFC9309, RobotsParser, _preserve_bare_query

QUERY_RULES = "User-agent: *\nDisallow: /*?\n"


@pytest.mark.parametrize(
    "line, expected",
    [
        # A bare trailing '?' gains an explicit '*'
        ("Disallow: /*?", "Disallow: /*?*"),
        ("Allow: /*?", "Allow: /*?*"),
        ("Disallow: /search?", "Disallow: /search?*"),
        # Case and spacing are normalised, not required
        ("disallow: /*?", "disallow: /*?*"),
        ("DISALLOW:/*?", "DISALLOW: /*?*"),
        ("Disallow:   /*?   ", "Disallow: /*?*"),
        # Already explicit, or no trailing '?': left alone
        ("Disallow: /*?*", "Disallow: /*?*"),
        ("Disallow: /private/", "Disallow: /private/"),
        ("Allow: /public/", "Allow: /public/"),
        # Non-rule directives are never rewritten, even ending in '?'
        ("User-agent: *", "User-agent: *"),
        ("Sitemap: https://example.com/sitemap.xml?", "Sitemap: https://example.com/sitemap.xml?"),
        ("", ""),
        ("# just a comment", "# just a comment"),
    ],
)
def test_preserve_bare_query_line_rewriting(line, expected):
    assert _preserve_bare_query(line) == expected


def test_preserve_bare_query_keeps_document_structure():
    """Untouched lines, blank lines and ordering survive verbatim.

    Compared line by line, since the only caller re-splits the result
    immediately; whether a trailing newline survives is deliberately unpinned.
    """
    source = "User-agent: *\nDisallow: /private/\n\nDisallow: /*?\nAllow: /public/\n"
    assert _preserve_bare_query(source).splitlines() == [
        "User-agent: *", "Disallow: /private/", "", "Disallow: /*?*", "Allow: /public/",
    ]


def test_preserve_bare_query_is_idempotent():
    once = _preserve_bare_query(QUERY_RULES)
    assert _preserve_bare_query(once) == once


def _can_fetch(rules, path, tmp_path):
    """Answer can_fetch for a host whose rules are pre-seeded in the cache.

    Nothing listens on the host, and can_fetch falls back to 'allowed' whenever a
    fetch fails, so any denial below can only have come from the cached rules.
    """
    host = "localhost:8098"
    parser = RobotsParser(cache_dir=str(tmp_path))
    parser._cache_rules(host, rules)
    assert parser._get_cached_rules(host)[1], "seeded rules should be fresh"
    return asyncio.run(parser.can_fetch(f"http://{host}{path}", "bot"))


@pytest.mark.parametrize("path", ["/", "/article", "/a/b/c"])
def test_query_disallow_keeps_plain_urls_crawlable(path, tmp_path):
    """'Disallow: /*?' must not take the whole site down."""
    assert _can_fetch(QUERY_RULES, path, tmp_path) is True


@pytest.mark.parametrize("path", ["/?page=2", "/article?ref=x", "/a/b?x=1&y=2"])
def test_query_disallow_denies_query_urls(path, tmp_path):
    assert _can_fetch(QUERY_RULES, path, tmp_path) is False


def test_ordinary_rules_still_apply(tmp_path):
    """The rewrite must not disturb rules that never had a trailing '?'."""
    rules = "User-agent: *\nDisallow: /private/\nAllow: /public/\n"
    assert _can_fetch(rules, "/public/page", tmp_path) is True
    assert _can_fetch(rules, "/private/secret", tmp_path) is False


def test_wildcard_patch_is_scoped_to_old_parsers():
    """The patch must be installed exactly where it is needed, and nowhere else.

    The RFC 9309 parser (3.14, and 3.13 releases with the backport) supports
    wildcards natively and ranks rules by match length; the patch returns a
    bool, which would flatten that ranking (see crawl4ai.utils).
    """
    from urllib.robotparser import RuleLine

    is_patched = RuleLine.applies_to.__name__ == "patched_applies_to"
    assert is_patched == (not _STDLIB_ROBOTS_RFC9309)


def test_rfc9309_detection_matches_the_stdlib():
    """The gate looks at the parser, not the version: 3.13 got the backport mid-series."""
    import inspect
    from urllib import robotparser

    src = inspect.getsource(robotparser.Entry.allowance)
    assert _STDLIB_ROBOTS_RFC9309 == ("best_match" in src)
    if sys.version_info >= (3, 14):
        assert _STDLIB_ROBOTS_RFC9309


@pytest.mark.parametrize(
    "path, expected",
    [("/a.php", False), ("/deep/a.php", False), ("/a.html", True)],
)
def test_wildcard_rules_work_on_every_python(path, expected, tmp_path):
    """Wildcard support is the whole point of the patch - it must survive the gate."""
    rules = "User-agent: *\nDisallow: /*.php\n"
    assert _can_fetch(rules, path, tmp_path) is expected


@pytest.mark.parametrize(
    "path, expected",
    [
        ("/report.pdf", False),
        ("/deep/report.pdf", False),
        ("/report.pdf.html", True),
        ("/report.pdf?download=1", True),
    ],
)
def test_end_anchor_rules_work_on_every_python(path, expected, tmp_path):
    rules = "User-agent: *\nDisallow: /*.pdf$\n"
    assert _can_fetch(rules, path, tmp_path) is expected


@pytest.mark.parametrize("path, expected", [("/", True), ("/page", False)])
def test_end_anchor_without_wildcard(path, expected, tmp_path):
    rules = "User-agent: *\nAllow: /$\nDisallow: /\n"
    assert _can_fetch(rules, path, tmp_path) is expected


@pytest.mark.parametrize(
    "rule, path, expected",
    [
        ("Disallow: /price%24", "/price", True),
        ("Disallow: /price%24", "/price$", False),
        ("Disallow: /price%24", "/price%24", False),
        ("Disallow: /price%24", "/price$sale", False),
        ("Disallow: /*/price%24", "/shop/price", True),
        ("Disallow: /*/price%24", "/shop/price$", False),
        ("Disallow: /*/price%24", "/shop/price$sale", False),
        ("Disallow: /2%2A2", "/2x2", True),
        ("Disallow: /2%2A2", "/2*2", False),
        ("Disallow: /2%2A2", "/2%2A2", False),
        ("Disallow: /2%2a2", "/2x2", True),
        ("Disallow: /2%2a2", "/2*2/more", False),
        ("Disallow: /*/2%2a2$", "/calc/2*2", False),
        ("Disallow: /*/2%2a2$", "/calc/2x2", True),
        ("Disallow: /*/2%2a2$", "/calc/2*2/more", True),
        ("Disallow: /foo%2524bar", "/foo$bar", True),
        ("Disallow: /foo%2524bar", "/foo%2524bar", False),
    ],
)
def test_percent_encoded_specials_stay_literal(rule, path, expected, tmp_path):
    rules = f"User-agent: *\n{rule}\n"
    assert _can_fetch(rules, path, tmp_path) is expected


@pytest.mark.skipif(
    not _STDLIB_ROBOTS_RFC9309,
    reason="longest-match Allow precedence only exists in the RFC 9309 stdlib parser",
)
@pytest.mark.parametrize(
    "path, expected",
    [("/public/a.html", True), ("/private/a.html", False), ("/public/a.txt", False)],
)
def test_allow_overrides_broad_disallow(path, expected, tmp_path):
    """Regression: the old unconditional patch denied /public/a.html on 3.14+."""
    rules = "User-agent: *\nDisallow: /\nAllow: /public/*.html\n"
    assert _can_fetch(rules, path, tmp_path) is expected


# A narrower Allow: competing with the bare-'?' Disallow:. On 3.14 the stdlib
# ranks rules by match length, and rewriting '/*?' to '/*?*' makes the Disallow
# match to end of string -- so the rewrite would beat the Allow: and deny a URL
# robots.txt permits. Below 3.14 the first matching rule wins regardless of
# length, so the rewrite is safe there and the Allow: still loses to nothing.
COMPETING_RULES = "User-agent: *\nAllow: /*?q=\nDisallow: /*?\n"


@pytest.mark.skipif(
    not _STDLIB_ROBOTS_RFC9309,
    reason="longest-match Allow precedence only exists in the RFC 9309 stdlib parser",
)
@pytest.mark.parametrize(
    "path, expected",
    [("/search?q=1", True), ("/search?x=1", False), ("/search", True)],
)
def test_query_allow_outranks_bare_query_disallow(path, expected, tmp_path):
    """Regression: _preserve_bare_query must not run on the RFC 9309 parser.

    '/*?*' matches longer than '/*?q=', so the rewrite would flip /search?q=1
    from allowed to denied.
    """
    assert _can_fetch(COMPETING_RULES, path, tmp_path) is expected


@pytest.mark.skipif(
    _STDLIB_ROBOTS_RFC9309,
    reason="the old parser takes the first matching rule, not the longest",
)
@pytest.mark.parametrize(
    "path, expected",
    [("/search?q=1", True), ("/search?x=1", False), ("/search", True)],
)
def test_query_allow_still_wins_below_py314(path, expected, tmp_path):
    """The same rules must give the same answers on the old parser, via the rewrite."""
    assert _can_fetch(COMPETING_RULES, path, tmp_path) is expected


# Wildcard rules competing with plain-prefix rules. Regression for Python 3.13
# releases that carry the RFC 9309 backport: the patch (gated on < 3.14) was
# still installed there and scored every wildcard match as 1, so any plain
# prefix rule beat it no matter which was longer.
@pytest.mark.skipif(
    not _STDLIB_ROBOTS_RFC9309,
    reason="longest-match precedence only exists in the RFC 9309 stdlib parser",
)
@pytest.mark.parametrize(
    "rules, path, expected",
    [
        ("Disallow: /shop/\nAllow: /shop/*.html", "/shop/item.html", True),
        ("Disallow: /shop/\nAllow: /shop/*.html", "/shop/item.php", False),
        ("Disallow: /private\nAllow: /private/*/public", "/private/x/public", True),
        ("Disallow: /*.pdf$\nAllow: /docs/", "/docs/guide.pdf", False),
        ("Disallow: /*.pdf$\nAllow: /docs/", "/docs/guide.html", True),
    ],
)
def test_wildcard_rules_compete_by_length(rules, path, expected, tmp_path):
    assert _can_fetch(f"User-agent: *\n{rules}\n", path, tmp_path) is expected


@pytest.mark.parametrize(
    "rule",
    ["Disallow: /" + "*a" * 12 + "*b", "Disallow: /" + "*a" * 12 + "*b$"],
)
def test_many_wildcards_do_not_backtrack(rule):
    """A hostile robots.txt must not stall the check. Matching '*' with a regex
    of '.*' groups backtracked polynomially: 5 stars on a 200-char path took
    over a minute. The check runs on the event loop, so it must stay fast.
    Runs in a child process: a stuck regex holds the GIL, so a thread can't time out."""
    code = (
        "import sys, crawl4ai.utils\n"
        "from urllib.robotparser import RobotFileParser\n"
        "rp = RobotFileParser()\n"
        "rp.parse(['User-agent: *', sys.argv[1]])\n"
        "print(rp.can_fetch('bot', 'http://e.test/' + 'a' * 2000))\n"
    )
    out = subprocess.run(
        [sys.executable, "-c", code, rule], capture_output=True, text=True, timeout=10
    )
    assert out.stdout.strip() == "True", out.stderr[-500:]


@pytest.mark.skipif(_STDLIB_ROBOTS_RFC9309, reason="the patch is only installed on the old stdlib parser")
def test_wildcard_match_agrees_with_regex():
    """The linear matcher gives the same answer as the old regex on small inputs."""
    from urllib.robotparser import RuleLine

    rng = random.Random(0)
    for _ in range(3000):
        path = "/" + "".join(rng.choice("ab*") for _ in range(rng.randint(0, 6)))
        if rng.random() < 0.3:
            path += "%24"
        filename = "/" + "".join(rng.choice("ab") for _ in range(rng.randint(0, 8)))
        rule = RuleLine("x", False)
        rule.path = path.replace("*", "%2A")
        regex = "^" + re.escape(rule.path.replace("%2A", "*")).replace("\\*", ".*")
        if regex.endswith("%24"):
            regex = regex[:-3] + "$"
        assert rule.applies_to(filename) == bool(re.match(regex, filename)), (path, filename)
