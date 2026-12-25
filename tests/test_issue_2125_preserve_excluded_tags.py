"""Issue #2125: preserve_tags / preserve_classes did nothing for tags in ``excluded_tags``.

Bug: PruningContentFilter removed every excluded tag (aside, nav, footer, header, form, ...) by name
before pruning, the only step that read the whitelist. PruningContentFilterLXML had no whitelist.
Expected: the whitelist wins over ``excluded_tags``, the same way in both engines. Without a
whitelist the output does not change.
"""

import json
import warnings

import pytest

from crawl4ai import CrawlerRunConfig
from crawl4ai.content_filter_strategy import PruningContentFilter
from crawl4ai.content_filter_strategy_lxml import PruningContentFilterLXML
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

ENGINES = ["bs4", "lxml"]
NOTE = "This sidebar note is real content the author wrote and wants to keep. " * 8
ARTICLE = (
    "<article><h1>Harbour report</h1><p>"
    + "The north pier was rebuilt this spring after the winter storms damaged it. " * 8
    + "</p></article>"
)
ASIDE = f'<aside class="box related"><h2>Related reading</h2><p>{NOTE}</p></aside>'
NAV = '<nav class="site-nav"><a href="/">Home</a> <a href="/about">About us</a></nav>'
FOOTER = '<footer class="site-footer"><p>Copyright 2026 Harbour Times</p></footer>'


def page(*parts):
    return "<html><body>" + "".join(parts) + "</body></html>"


def make(engine, **kw):
    cls = PruningContentFilter if engine == "bs4" else PruningContentFilterLXML
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return cls(**kw)


def run(engine, html, **kw):
    return " ".join(make(engine, **kw).filter_content(html))


@pytest.mark.parametrize("engine", ENGINES)
class TestWhitelistWins:
    def test_preserve_tags_keeps_an_excluded_tag(self, engine):
        out = run(engine, page(ARTICLE, ASIDE), preserve_tags=["aside"])
        assert "Related reading" in out and "north pier" in out

    def test_preserve_classes_keeps_an_excluded_tag(self, engine):
        out = run(engine, page(ARTICLE, ASIDE), preserve_classes=["related"])
        assert "Related reading" in out

    def test_a_footer_that_scores_low_is_kept(self, engine):
        out = run(engine, page(ARTICLE, FOOTER), preserve_classes=["site-footer"])
        assert "Copyright 2026" in out

    def test_a_link_only_nav_is_kept_whole(self, engine):
        assert "About us" in run(engine, page(ARTICLE, NAV), preserve_tags=["nav"])

    def test_text_after_a_removed_and_a_kept_tag_stays(self, engine):
        html = page(f"<div><p>{NOTE}</p>{NAV}one tail{FOOTER}two tail</div>")
        out = run(engine, html, preserve_tags=["footer"])
        assert "one tail" in out and "two tail" in out and "About us" not in out

    def test_fit_markdown(self, engine):
        generator = DefaultMarkdownGenerator(
            content_filter=make(engine, preserve_tags=["footer"])
        )
        fit = generator.generate_markdown(page(ARTICLE, NAV, FOOTER)).fit_markdown
        assert "Copyright 2026" in fit and "About us" not in fit


@pytest.mark.parametrize("engine", ENGINES)
class TestUnchanged:
    def test_excluded_tags_are_removed_by_default(self, engine):
        out = run(engine, page(ARTICLE, ASIDE, NAV, FOOTER))
        assert "north pier" in out
        for gone in ("Related reading", "About us", "Copyright 2026"):
            assert gone not in out

    @pytest.mark.parametrize(
        "kw", [{"preserve_tags": ["aside"]}, {"preserve_classes": ["related"]}]
    )
    def test_other_excluded_tags_are_still_removed(self, engine, kw):
        out = run(engine, page(ARTICLE, ASIDE, NAV, FOOTER), **kw)
        assert "About us" not in out and "Copyright 2026" not in out

    def test_a_class_must_match_as_a_whole_word(self, engine):
        out = run(engine, page(ARTICLE, ASIDE), preserve_classes=["relate"])
        assert "Related reading" not in out

    def test_preserve_tag_outside_excluded_tags(self, engine):
        html = page(f"<div>{ARTICLE}<cite>Port Authority</cite></div>")
        kw = {"min_word_threshold": 5}
        assert "Port Authority" not in run(engine, html, **kw)
        assert "Port Authority" in run(engine, html, preserve_tags=["cite"], **kw)


@pytest.mark.parametrize("engine", ENGINES)
class TestNested:
    def test_excluded_tag_inside_a_preserved_one_is_removed(self, engine):
        aside = f'<aside class="related"><p>{NOTE}</p>{NAV}</aside>'
        out = run(engine, page(ARTICLE, aside), preserve_classes=["related"])
        assert "sidebar note" in out and "About us" not in out

    @pytest.mark.parametrize("outer", ["nav", "header", "footer", "aside"])
    def test_preserved_tag_inside_a_removed_one_is_removed(self, engine, outer):
        # The first excluded tag takes its children with it. Reading the class of
        # such a child raised TypeError in the BeautifulSoup engine.
        html = page(
            ARTICLE, f'<{outer}><nav class="keep"><a href="/">Home</a></nav></{outer}>'
        )
        assert "Home" not in run(engine, html, preserve_classes=["keep"])

    def test_preserved_nav_in_a_preserved_nav(self, engine):
        html = page(
            ARTICLE, '<nav class="keep"><nav class="keep"><a>Home</a></nav></nav>'
        )
        assert "Home" in run(engine, html, preserve_classes=["keep"])


def test_preserved_body_keeps_everything_but_excluded_tags():
    html = f'<body class="fit"><p>Short credit.</p>{NAV}</body>'
    for engine in ENGINES:
        f = make(engine, min_word_threshold=10, preserve_classes=["fit"])
        assert f.filter_content(html) == ["<p>Short credit.</p>"]


@pytest.mark.parametrize("min_words", [None, 5])
@pytest.mark.parametrize("threshold_type", ["fixed", "dynamic"])
@pytest.mark.parametrize(
    "kw",
    [
        {},
        {"preserve_tags": ["aside", "footer"]},
        {"preserve_classes": ["site-nav", "related"]},
        {"preserve_tags": ["span", "header"], "preserve_classes": ["site-footer"]},
    ],
)
def test_both_engines_give_the_same_blocks(kw, threshold_type, min_words):
    html = page(
        f"<header><h1>Paper</h1>{NAV}</header>",
        f"<div>{ARTICLE}<!-- note -->{ASIDE}tail <span>x</span></div>",
        f'<div class="wrap">{NAV}between{FOOTER}after</div>',
        f"<aside>{NAV}<footer><p>{NOTE}</p></footer></aside>",
    )
    kw = {**kw, "threshold_type": threshold_type, "min_word_threshold": min_words}
    assert make("bs4", **kw).filter_content(html) == make("lxml", **kw).filter_content(
        html
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_whitelist_survives_dump_and_load(engine):
    # Crawl4aiDockerClient sends the filter to the server through dump()/load().
    f = make(engine, preserve_tags=["footer"], preserve_classes=["related"])
    config = CrawlerRunConfig(
        markdown_generator=DefaultMarkdownGenerator(content_filter=f)
    )
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        loaded = CrawlerRunConfig.load(json.loads(json.dumps(config.dump())))
    f = loaded.markdown_generator.content_filter
    assert f.preserve_tags == {"footer"} and f.preserve_classes == {"related"}
