import pytest

from migrator.precheck import MAX_LINES, precheck, static_check


def test_too_long():
    r = static_check("x=1;\n" * (MAX_LINES + 1))
    assert not r.ok and r.kind == "rejected" and "300" in r.reason


def test_max_lines_ok():
    assert static_check("x=1;\n" * MAX_LINES).ok


def test_forbidden_call():
    r = static_check("system('ls');")
    assert not r.ok and "system" in r.reason


def test_forbidden_command_syntax():
    assert not static_check("load data.mat").ok


def test_shell_escape():
    assert not static_check("x = 1;\n  !ls").ok


def test_word_boundary():
    assert static_check("evaluation = 3;\nmy_input = 2;").ok


def test_struct_field_named_like_forbidden_is_ok():
    assert static_check("s.load = 3;").ok


def test_ignores_comments_and_strings():
    assert static_check("% system('x')\ns = 'input';\nt = \"eval\";\n%{\nsystem('y')\n%}\nz = 1;").ok


def test_transpose_is_not_a_string():
    # x' ... ' would swallow `system` if the transpose quote were read as a string opener
    assert not static_check("y = x'; system('ls'); z = 'a';").ok


def test_random_flag():
    assert "random" in static_check("x = rand(3);").flags


def test_time_flag():
    assert "time" in static_check("tic; x=1; t=toc;").flags


def test_flags_do_not_reject():
    assert static_check("x = randn(2);").ok


@pytest.mark.octave
def test_octave_failure_is_cant_verify():
    r = precheck("x = nonexistent_toolbox_fn(1);")
    assert not r.ok and r.kind == "cant_verify"
    assert r.reason.startswith("Can't verify (Octave error)")


@pytest.mark.octave
def test_static_rejection_skips_octave():
    r = precheck("system('ls');")
    assert r.kind == "rejected" and r.reference is None


@pytest.mark.octave
def test_ok_returns_reference():
    r = precheck("x = 1;")
    assert r.ok and r.kind == "ok" and r.reference.variables["x"] == 1


# --- final review I1: common engineering names used as variables are fine
def test_forbidden_names_as_variables_are_ok():
    assert static_check("cd = 0.47;\nF = 0.5*1.2*3^2*cd*2;").ok
    assert static_check("load = 500;\nstress = load/0.01;").ok
    assert static_check("input = [1 2 3];\ny = input(2);").ok


def test_text_after_continuation_is_comment():
    assert static_check("x = 1 + ... see system notes\n  2;").ok


def test_unassigned_bare_forbidden_name_is_still_rejected():
    assert not static_check("x = input;").ok
