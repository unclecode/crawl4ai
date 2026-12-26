import pytest

from crawl4ai.script import compile as compile_c4a
from crawl4ai.script.c4ai_script import compile_string


@pytest.mark.parametrize(
    ("command", "expected_event", "expected_button", "expected_detail"),
    [
        ("CLICK 100 200", "click", 0, 1),
        ("DOUBLE_CLICK 100 200", "dblclick", 0, 2),
        ("RIGHT_CLICK 100 200", "contextmenu", 2, 1),
    ],
)
def test_coordinate_click_commands_emit_matching_mouse_event(
    command: str, expected_event: str, expected_button: int, expected_detail: int
) -> None:
    result = compile_c4a(command)
    assert result.success
    assert len(result.js_code) == 1

    js = result.js_code[0]
    assert "document.elementFromPoint(100,200)" in js
    assert (
        f"new MouseEvent('{expected_event}',{{bubbles:true,button:{expected_button},detail:{expected_detail}}})"
        in js
    )


@pytest.mark.parametrize(
    ("command", "expected_event", "expected_button", "expected_detail"),
    [
        ("CLICK `button.save`", "click", 0, 1),
        ("DOUBLE_CLICK `button.save`", "dblclick", 0, 2),
        ("RIGHT_CLICK `button.save`", "contextmenu", 2, 1),
    ],
)
def test_selector_click_commands_emit_matching_mouse_event(
    command: str, expected_event: str, expected_button: int, expected_detail: int
) -> None:
    js_list = compile_string(command)
    assert len(js_list) == 1

    js = js_list[0]
    assert "document.querySelector('button.save')" in js
    assert (
        f"new MouseEvent('{expected_event}',{{bubbles:true,button:{expected_button},detail:{expected_detail}}})"
        in js
    )


def test_coordinate_double_and_right_click_inside_control_flow() -> None:
    script = """
    IF (EXISTS `#canvas`) THEN DOUBLE_CLICK 50 75 ELSE RIGHT_CLICK 10 20
    REPEAT (RIGHT_CLICK 30 40, 2)
    """
    result = compile_c4a(script)
    assert result.success
    assert len(result.js_code) == 2

    if_js, repeat_js = result.js_code
    assert "document.elementFromPoint(50,75)" in if_js
    assert "new MouseEvent('dblclick',{bubbles:true,button:0,detail:2})" in if_js
    assert "document.elementFromPoint(10,20)" in if_js
    assert "new MouseEvent('contextmenu',{bubbles:true,button:2,detail:1})" in if_js

    assert "document.elementFromPoint(30,40)" in repeat_js
    assert "new MouseEvent('contextmenu',{bubbles:true,button:2,detail:1})" in repeat_js
