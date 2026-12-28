"""config.yml crawler.base_config must also fill False and number defaults.

https://github.com/unclecode/crawl4ai/issues/2121

Bug: the fill rule set a base value only when the loaded field was None or "",
so a field whose CrawlerRunConfig default is False or a number (simulate_user,
check_robots_txt, page_timeout, ...) never got the server default.
Expected: such a field takes a plain base value when the client did not send it;
a value the client sent still wins (#1505). No browser and no network: the
crawler records the config it is given.
"""

import asyncio

import pytest

from test_crawler_configs_routing import RecordingCrawler, _install


def _config(server_module, base):
    return {
        **server_module.config,
        "crawler": {**server_module.config["crawler"], "base_config": base},
    }


def _run(
    server_module,
    monkeypatch,
    base,
    crawler_config,
    entries=None,
    stream=False,
    urls=("https://example.com/",),
):
    """The config(s) the crawl handler gives the crawler."""
    crawler = RecordingCrawler()
    api = _install(monkeypatch, crawler)
    handler = api.handle_stream_crawl_request if stream else api.handle_crawl_request
    asyncio.run(
        handler(
            urls=list(urls),
            browser_config={},
            crawler_config=crawler_config,
            config=_config(server_module, base),
            crawler_configs=entries,
        )
    )
    [(method, _, cfg)] = crawler.calls
    return method, cfg


def _single(server_module, monkeypatch, base, crawler_config):
    """The config /crawl uses for one URL and no list."""
    return _run(server_module, monkeypatch, base, crawler_config)[1]


def _listed(server_module, monkeypatch, base, entries, stream=False):
    """The configs /crawl (or /crawl/stream) gets from a per-URL list."""
    urls = [f"https://example.com/{i}" for i in range(len(entries))]
    method, cfgs = _run(
        server_module, monkeypatch, base, {}, entries=entries, stream=stream, urls=urls
    )
    assert method == "arun_many"
    return cfgs


def TYPED(params):
    return {"type": "CrawlerRunConfig", "params": params}


def DICT(value):
    return {"type": "dict", "value": value}


# -- bug cases: a field the client did not send gets the server default -------


@pytest.mark.parametrize(
    "base, sent, field, expected",
    [
        ({"simulate_user": True}, {}, "simulate_user", True),
        (
            {"check_robots_txt": True},
            {"word_count_threshold": 3},
            "check_robots_txt",
            True,
        ),
        ({"page_timeout": 30000}, {}, "page_timeout", 30000),
        # YAML loads 2 as an int; the default is a float
        ({"delay_before_return_html": 2}, {}, "delay_before_return_html", 2),
        ({"css_selector": "main"}, {}, "css_selector", "main"),
        # semaphore_count is not on the untrusted allowlist: the gate drops the
        # client's value, so the client did not really set it.
        ({"semaphore_count": 3}, {"semaphore_count": 10}, "semaphore_count", 3),
        (
            {"check_robots_txt": True},
            TYPED({"word_count_threshold": 3}),
            "check_robots_txt",
            True,
        ),
        # load() accepts params as [[key, value], ...]
        (
            {"check_robots_txt": True},
            TYPED([["word_count_threshold", 3]]),
            "check_robots_txt",
            True,
        ),
    ],
)
def test_default_fills_a_field_the_client_did_not_send(
    server_module, monkeypatch, base, sent, field, expected
):
    cfg = _single(server_module, monkeypatch, base, sent)
    assert getattr(cfg, field) == expected


@pytest.mark.parametrize("stream", [False, True])
def test_default_fills_a_list_entry(server_module, monkeypatch, stream):
    [cfg] = _listed(
        server_module,
        monkeypatch,
        {"check_robots_txt": True},
        [TYPED({"url_matcher": "*"})],
        stream,
    )
    assert cfg.check_robots_txt is True


# -- the client's own value wins (#1505), in every shape load() accepts -------


@pytest.mark.parametrize(
    "sent",
    [
        {"check_robots_txt": False},
        TYPED({"check_robots_txt": False}),
        TYPED([["check_robots_txt", False]]),  # load() accepts key/value pairs
        DICT({"check_robots_txt": False}),
        # load() reads "value" when type is "dict", even next to "params"
        {
            "type": "dict",
            "params": {"word_count_threshold": 3},
            "value": {"check_robots_txt": False},
        },
    ],
    ids=["flat", "typed", "typed-pairs", "dict", "dict-with-params"],
)
def test_client_value_wins_single(server_module, monkeypatch, sent):
    cfg = _single(server_module, monkeypatch, {"check_robots_txt": True}, sent)
    assert cfg.check_robots_txt is False


@pytest.mark.parametrize("stream", [False, True])
def test_each_list_entry_is_decided_on_its_own_keys(server_module, monkeypatch, stream):
    cfgs = _listed(
        server_module,
        monkeypatch,
        {"check_robots_txt": True, "css_selector": "main"},
        [
            TYPED(
                {
                    "url_matcher": "*/0",
                    "check_robots_txt": False,
                    "css_selector": "#own",
                }
            ),
            {"url_matcher": "*/1"},
        ],
        stream,
    )
    assert [(c.check_robots_txt, c.css_selector) for c in cfgs] == [
        (False, "#own"),
        (True, "main"),
    ]


@pytest.mark.parametrize(
    "base, sent, field, expected",
    [
        ({"css_selector": "main"}, {"css_selector": None}, "css_selector", "main"),
        ({"css_selector": "main"}, {"css_selector": ""}, "css_selector", "main"),
        (
            {"check_robots_txt": True},
            {"check_robots_txt": None},
            "check_robots_txt",
            True,
        ),
    ],
)
def test_client_null_or_empty_still_gets_default_as_on_develop(
    server_module, monkeypatch, base, sent, field, expected
):
    cfg = _single(server_module, monkeypatch, base, sent)
    assert getattr(cfg, field) == expected


# -- which base values are taken -----------------------------------------------


# Plain base values only: the value is set on the loaded config, so it must be
# of the type the field holds. Anything else stays as it was before the fix.
@pytest.mark.parametrize(
    "base",
    [
        {"cache_mode": "enabled"},  # an enum: a bare string would match no mode
        {"match_mode": "and"},
        {"page_timeout": "abc"},
        {"page_timeout": ""},
        {"page_timeout": None},
        {"page_timeout": True},
        {"max_retries": 1.5},  # a float for an int field: range() would raise
        {"check_robots_txt": "yes"},
        {"check_robots_txt": 1},
        {"wait_until": ""},
        {"excluded_tags": ["nav"]},
        {"markdown_generator": {"type": "DefaultMarkdownGenerator", "params": {}}},
        {"to_dict": True},  # a method, not a field
        {"simulate_users": True},  # a typo
        {"bypass_cache": True},  # deprecated: setting it raises
    ],
    ids=lambda b: "-".join(f"{k}={v!r}"[:32] for k, v in b.items()),
)
def test_base_value_of_another_type_is_not_applied(server_module, monkeypatch, base):
    plain = _single(server_module, monkeypatch, {}, {})
    cfg = _single(server_module, monkeypatch, base, {})
    assert cfg.dump() == plain.dump()
    assert callable(cfg.to_dict)


def test_client_value_that_loads_as_none_still_gets_default(server_module, monkeypatch):
    # load() drops an unknown type to None; None takes the base value, as before.
    sent = {"word_count_threshold": {"type": "NoSuchType", "params": {}}}
    cfg = _single(server_module, monkeypatch, {"word_count_threshold": 300}, sent)
    assert cfg.word_count_threshold == 300


def test_base_stream_does_not_change_the_route(server_module, monkeypatch):
    # The route (stream or not) is picked from the request; a base "stream"
    # would hand the non-stream handler an async generator.
    method, cfg = _run(server_module, monkeypatch, {"stream": True}, {})
    assert method == "arun" and cfg.stream is False


BFS = {"type": "BFSDeepCrawlStrategy", "params": {"max_depth": 1}}


@pytest.mark.parametrize("entries", [None, [{"url_matcher": "*"}]])
def test_base_deep_crawl_is_not_applied(server_module, monkeypatch, entries):
    # The one-URL and governor checks are about the request; a base deep crawl
    # would also turn a one-URL list request into a wrong 400.
    method, cfg = _run(
        server_module, monkeypatch, {"deep_crawl_strategy": BFS}, {}, entries=entries
    )
    cfg = cfg[0] if isinstance(cfg, list) else cfg
    assert cfg.deep_crawl_strategy is None


def test_base_fetch_ssl_is_not_added_to_a_client_deep_crawl(
    server_module, monkeypatch
):
    # A request may not combine deep_crawl_strategy and fetch_ssl_certificate (the
    # certificate fetch goes around the egress proxy); the base must not add it.
    monkeypatch.setenv("CRAWL4AI_ALLOW_DEEP_CRAWL", "true")
    base = {"fetch_ssl_certificate": True, "check_robots_txt": True}
    cfg = _single(server_module, monkeypatch, base, {"deep_crawl_strategy": BFS})
    assert type(cfg.deep_crawl_strategy).__name__ == "BFSDeepCrawlStrategy"
    assert cfg.fetch_ssl_certificate is False and cfg.check_robots_txt is True


# -- stock default and request rules -------------------------------------------


def test_stock_config_has_no_base_values():
    # The stock simulate_user: true has not applied since 0.7.5 (this bug). It is
    # removed so that the fix does not change what a default server does.
    import utils

    assert utils.DEFAULT_CONFIG["crawler"]["base_config"] == {}
    assert utils.load_config()["crawler"]["base_config"] == {}


@pytest.mark.parametrize("where", ["single", "list", "list-stream"])
@pytest.mark.parametrize(
    "sent",
    [
        DICT(TYPED({"js_code": "alert(1)"})),
        {"semaphore_count": {"type": "LLMConfig", "params": {}}},
    ],
    ids=["dict-wrapped-typed", "forbidden-type-in-dropped-field"],
)
def test_request_rules_hold_with_base_values(server_module, monkeypatch, where, sent):
    # load() refuses these (400 on develop); a base value must not turn that into a 200.
    base = {"check_robots_txt": True}
    with pytest.raises(Exception) as e:
        if where == "single":
            _single(server_module, monkeypatch, base, sent)
        else:
            _listed(
                server_module, monkeypatch, base, [sent], stream=where == "list-stream"
            )
    assert getattr(e.value, "status_code", 400) == 400
