"""SETVAR values reach every command that uses them.

The compiler replaced $variables only in top-level TYPE, EVAL and SET
commands, and it changed the command objects in place. So a command inside
IF or REPEAT kept the literal "$name", and a procedure called twice kept the
value from its first call, because both calls share one procedure body.
"""

from crawl4ai.script import compile as compile_c4a


def _js(script):
    result = compile_c4a(script)
    assert result.success, result.first_error
    return "\n".join(result.js_code)


def test_variable_inside_if_then():
    js = _js('SETVAR q = "laptop"\nIF (EXISTS `#search`) THEN TYPE $q')
    assert "'laptop'" in js
    assert "$q" not in js


def test_variable_inside_if_else():
    js = _js(
        'SETVAR q = "laptop"\n'
        "IF (EXISTS `#search`) THEN CLICK `#search` ELSE TYPE $q"
    )
    assert "'laptop'" in js
    assert "$q" not in js


def test_variable_inside_repeat():
    js = _js('SETVAR q = "x"\nREPEAT (TYPE $q, 2)')
    assert "'x'" in js
    assert "$q" not in js


def test_variable_in_procedure_called_from_if():
    js = _js(
        'SETVAR email = "user@example.com"\n'
        "PROC login\n"
        "  TYPE $email\n"
        "ENDPROC\n"
        "IF (EXISTS `#login`) THEN login"
    )
    assert "'user@example.com'" in js
    assert "$email" not in js


def test_procedure_called_twice_uses_the_current_value():
    script = (
        "PROC fill\n"
        "  TYPE $v\n"
        "ENDPROC\n"
        'SETVAR v = "first"\n'
        "fill\n"
        'SETVAR v = "second"\n'
        "fill"
    )
    js_code = compile_c4a(script).js_code
    assert len(js_code) == 2
    assert "'first'" in js_code[0]
    assert "'second'" in js_code[1]


SETS_AND_USES = 'PROC p\n  SETVAR x = "a"\n  TYPE $x\nENDPROC\n'


def test_procedure_that_sets_a_variable_called_from_if():
    js = _js(SETS_AND_USES + "IF (EXISTS `#f`) THEN p")
    assert _js(SETS_AND_USES + "p") in js
    assert "$x" not in js


def test_procedure_that_sets_a_variable_called_from_repeat():
    js = _js(SETS_AND_USES + "REPEAT (p, 2)")
    assert _js(SETS_AND_USES + "p") in js
    assert "$x" not in js


def test_top_level_variable_still_works():
    js = _js('SETVAR email = "user@example.com"\nTYPE $email')
    assert "'user@example.com'" in js
