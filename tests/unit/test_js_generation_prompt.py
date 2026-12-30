from pathlib import Path
from runpy import run_path

# Load the constants without initializing the crawler or its browser dependencies.
PROMPTS_PATH = Path(__file__).resolve().parents[2] / "crawl4ai" / "prompts.py"
PROMPT = run_path(str(PROMPTS_PATH))["GENERATE_JS_SCRIPT_PROMPT"]


def test_js_prompt_size():
    # Offline guard against duplicated sections. Token counts vary by model.
    assert len(PROMPT.encode("utf-8")) <= 6200


def test_prompt_opens_with_direct_browser_js_instruction():
    first_line = PROMPT.strip().splitlines()[0]
    assert "JavaScript" in first_line
    assert "browser" in first_line
    assert "world-class" not in PROMPT
    assert "────" not in PROMPT


def test_unique_worked_examples_preserved_once():
    for marker in (
        '<div class="user-auth-module" id="login-widget">',
        '<section data-testid="product-details-main">',
        "searchInput.value = 'r2d2'",
        "await waitForNewItem()",
        "passInput.value = 'USER_PASS'",
    ):
        assert PROMPT.count(marker) == 1


def test_wait_for_element_contract_preserved():
    assert "const waitForElement" in PROMPT
    assert "new MutationObserver" in PROMPT
    assert "observer.disconnect(); resolve(el);" in PROMPT
    assert "observer.disconnect(); reject(new Error(" in PROMPT
    assert "Timeout waiting for ${selector}" in PROMPT


def test_events_shadow_dom_iframe_and_idempotence_preserved():
    for snippet in (
        "input.dispatchEvent(new Event('input', { bubbles: true }))",
        "input.dispatchEvent(new Event('change', { bubbles: true }))",
        "element.shadowRoot.querySelector(...)",
        "iframe.contentDocument.querySelector(...)",
        "Never use `document.write()`.",
        '[data-testid="logout-button"]',
    ):
        assert snippet in PROMPT


def test_selector_priorities_and_output_constraints_preserved():
    for snippet in (
        '`[data-testid="submit-button"]`',
        "`#main-content`",
        '`[aria-label="Close dialog"]`',
        '`div[id="login-widget"] form button[type="submit"]`',
        '`[data-testid="product-details-main"] .add-to-cart-btn`',
        "`div > span:nth-child(3)`",
        "`.button-gR3xY_s`",
        "//div[contains(@class, 'button')]",
        "(async () => { ... })();",
        "CODE ONLY",
        "markdown fences",
        "`input` and `change`",
    ):
        assert snippet in PROMPT
