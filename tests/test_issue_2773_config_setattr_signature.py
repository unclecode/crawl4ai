"""Issue #2773: CrawlerRunConfig.__setattr__ reads the __init__ signature on every attribute set.

Bug: ``CrawlerRunConfig.__setattr__`` (and the copies in ``LLMExtractionStrategy``
and ``LLMContentFilter``) calls ``inspect.signature(self.__init__)`` on EVERY
attribute set, also for attributes that are not deprecated. ``CrawlerRunConfig()``
sets ~100 attributes, so one construction (and one ``clone()``) reads the
signature of a 101-parameter ``__init__`` ~100 times (5-27 ms).

Expected: the signature is read only for the deprecated names in
``_UNWANTED_PROPS``, which need its defaults. The deprecation errors, subclasses
and dynamic attributes behave as before (the read itself is unchanged).

The perf tests count ``inspect.signature`` calls (deterministic), not time.
"""

import inspect

import pytest

from crawl4ai import LLMConfig
from crawl4ai.async_configs import CrawlerRunConfig
from crawl4ai.cache_context import CacheMode
from crawl4ai.content_filter_strategy import LLMContentFilter
from crawl4ai.extraction_strategy import LLMExtractionStrategy


@pytest.fixture
def signature_calls(monkeypatch):
    """Count calls to inspect.signature (the modules call it as inspect.signature)."""
    calls = []
    real = inspect.signature

    def counting(obj, *args, **kwargs):
        calls.append(getattr(obj, "__qualname__", repr(obj)))
        return real(obj, *args, **kwargs)

    monkeypatch.setattr(inspect, "signature", counting)
    return calls


def _llm_config():
    return LLMConfig(provider="openai/gpt-4o-mini", api_token="test-token")


# --- the bug: the signature is read on every attribute set ------------------


def test_setting_a_normal_attribute_does_not_read_the_signature(signature_calls):
    config = CrawlerRunConfig()
    signature_calls.clear()
    config.stream = True
    config.cache_mode = CacheMode.BYPASS
    assert signature_calls == []


def test_building_a_config_reads_the_signature_only_for_deprecated_names(
    signature_calls,
):
    # __init__ sets the 4 deprecated flags (to their defaults): at most 1 read each.
    for _ in range(5):
        CrawlerRunConfig()
    assert len(signature_calls) <= 5 * len(CrawlerRunConfig._UNWANTED_PROPS)


def test_clone_reads_the_signature_only_for_deprecated_names(signature_calls):
    config = CrawlerRunConfig()
    signature_calls.clear()
    config.clone(stream=True)
    # the new object's 4 deprecated flags + 1 read in from_kwargs (unchanged)
    assert len(signature_calls) <= len(CrawlerRunConfig._UNWANTED_PROPS) + 1


@pytest.mark.parametrize("cls", [LLMExtractionStrategy, LLMContentFilter])
def test_llm_strategy_reads_the_signature_only_for_deprecated_names(
    cls, signature_calls
):
    obj = cls(llm_config=_llm_config())
    assert len(signature_calls) <= len(cls._UNWANTED_PROPS)
    signature_calls.clear()
    obj.verbose = True
    assert signature_calls == []


# --- behaviour that must not change (pass before and after the fix) ----------


@pytest.mark.parametrize(
    "name", ["bypass_cache", "disable_cache", "no_cache_read", "no_cache_write"]
)
def test_setting_a_deprecated_flag_to_true_still_raises(name):
    config = CrawlerRunConfig()
    with pytest.raises(AttributeError, match=f"Setting '{name}' is deprecated"):
        setattr(config, name, True)


def test_deprecated_flag_compares_by_identity_with_the_default():
    # `value is not default`: only the exact default object (False) is allowed.
    config = CrawlerRunConfig()
    config.disable_cache = False
    for value in (None, 0):
        with pytest.raises(AttributeError, match="is deprecated"):
            config.disable_cache = value


def test_deprecated_flag_in_the_constructor_still_raises():
    with pytest.raises(AttributeError, match="Setting 'bypass_cache' is deprecated"):
        CrawlerRunConfig(bypass_cache=True)


def test_getting_a_deprecated_name_still_raises():
    config = CrawlerRunConfig()
    del config.__dict__["bypass_cache"]
    with pytest.raises(AttributeError, match="Getting 'bypass_cache' is deprecated"):
        config.bypass_cache


def test_dynamic_attributes_still_work():
    config = CrawlerRunConfig()
    config.my_custom_field = {"a": 1}
    assert config.my_custom_field == {"a": 1}
    with pytest.raises(AttributeError, match="has no attribute 'not_set'"):
        config.not_set


def test_subclass_uses_its_own_init_defaults():
    class LegacyConfig(CrawlerRunConfig):
        def __init__(self, bypass_cache=None, **kwargs):
            super().__init__(**kwargs)

    # The subclass's own default (None) is the allowed value, as before.
    # (Its super().__init__ sets bypass_cache=False, which is not the subclass default.)
    with pytest.raises(AttributeError, match="Setting 'bypass_cache' is deprecated"):
        LegacyConfig()

    class ExtraConfig(CrawlerRunConfig):
        def __init__(
            self,
            extra=1,
            bypass_cache=False,
            disable_cache=False,
            no_cache_read=False,
            no_cache_write=False,
            **kwargs,
        ):
            super().__init__(**kwargs)
            self.extra = extra

    config = ExtraConfig(extra=5, stream=True)
    assert config.extra == 5 and config.stream is True
    with pytest.raises(AttributeError, match="Setting 'no_cache_read' is deprecated"):
        config.no_cache_read = True


def test_changed_init_defaults_are_seen():
    class Changing(CrawlerRunConfig):
        def __init__(
            self,
            bypass_cache=False,
            disable_cache=False,
            no_cache_read=False,
            no_cache_write=False,
            **kwargs,
        ):
            CrawlerRunConfig.__init__(self, **kwargs)

    config = Changing()
    Changing.__init__.__defaults__ = (True, False, False, False)
    config.bypass_cache = True  # True is now the default: allowed
    with pytest.raises(AttributeError, match="Setting 'bypass_cache' is deprecated"):
        config.bypass_cache = False


@pytest.mark.parametrize("cls", [LLMExtractionStrategy, LLMContentFilter])
def test_llm_strategies_deprecated_props_still_raise(cls):
    obj = cls(llm_config=_llm_config())
    with pytest.raises(AttributeError, match="Setting 'provider' is deprecated"):
        obj.provider = "openai/gpt-4o"
    with pytest.raises(AttributeError, match="Setting 'api_token' is deprecated"):
        obj.api_token = "x"
    obj.api_token = None  # the default: allowed
    obj.my_dynamic = 3
    assert obj.my_dynamic == 3


def test_config_state_and_round_trips_are_unchanged():
    config = CrawlerRunConfig(
        word_count_threshold=5,
        css_selector="main",
        excluded_tags=["nav"],
        cache_mode=CacheMode.BYPASS,
        stream=True,
        wait_until="load",
    )
    plain = (str, int, float, bool, type(None), list, tuple, dict, CacheMode)

    def simple(cfg):
        return {k: v for k, v in cfg.to_dict().items() if isinstance(v, plain)}

    clone = config.clone(verbose=False)
    assert clone.css_selector == "main" and clone.verbose is False
    assert clone.to_dict().keys() == config.to_dict().keys()
    assert simple(clone) == {**simple(config), "verbose": False}
    assert simple(CrawlerRunConfig.load(config.dump())) == simple(config)
