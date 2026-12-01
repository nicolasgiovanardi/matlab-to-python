from migrator.matlab_text import assigned_names, split_statements


def kinds(src):
    return [(s.kind, s.text) for s in split_statements(src)]


def test_semicolon_split():
    st = split_statements("a = 1; b = 2")
    assert [s.text for s in st] == ["a = 1", "b = 2"] and [s.sep for s in st] == [";", ""]


def test_comma_inside_brackets_is_not_a_separator():
    assert [s.text for s in split_statements("x = [1, 2]; y = f(3, 4), z = {1, 2};")] == \
        ["x = [1, 2]", "y = f(3, 4)", "z = {1, 2}"]


def test_single_line_if():
    assert [k for k, _ in kinds("if a, b = 1; end")] == ["open", "simple", "close"]


def test_end_inside_index_is_not_close():
    assert [k for k, _ in kinds("x(end) = 3;")] == ["simple"]


def test_identifier_starting_with_end():
    assert [k for k, _ in kinds("endpoint = 4;\nend_val = 1;")] == ["simple", "simple"]


def test_continuation_joins_lines():
    st = split_statements("y = 1 + ...\n  2;\nz = 3;")
    assert len(st) == 2 and st[0].line == 1 and st[1].line == 3
    assert st[0].assigns == ["y"]


def test_string_with_separators_not_split():
    st = split_statements("s = 'a; b = 2';\nt = \"x, y\";")
    assert [s.text for s in st] == ["s = 'a; b = 2'", 't = "x, y"']


def test_comment_dropped_and_block_comment_ignored():
    st = split_statements("%{\nx = 1;\n%}\ny = 2; % set y\n% z = 3;")
    assert [s.text for s in st] == ["y = 2"] and st[0].line == 4


def test_depth_and_keywords():
    st = split_statements("for k = 1:3\n  if k > 1\n    x = k;\n  else\n    x = 0;\n  end\nend\n")
    assert [(s.kind, s.keyword, s.depth_before) for s in st] == [
        ("open", "for", 0), ("open", "if", 1), ("simple", None, 2), ("mid", "else", 2),
        ("simple", None, 2), ("close", "end", 2), ("close", "end", 1)]
    assert st[0].assigns == ["k"]


def test_switch_case():
    st = split_statements("switch u\n  case {'a', 'b'}\n    s = 1;\n  otherwise\n    s = 2;\nend")
    assert [s.kind for s in st] == ["open", "mid", "simple", "mid", "simple", "close"]


def test_function_header():
    st = split_statements("function [a, b] = f(x)\n  a = x; b = 2*x;\nend")
    assert (st[0].kind, st[0].keyword) == ("open", "function") and st[0].assigns == []


def test_assigned_names():
    assert assigned_names("[m, ~, s] = f(x)") == ["m", "s"]
    assert assigned_names("x(x == 3) = 0") == ["x"]
    assert assigned_names("s.a.b = 1") == ["s"]
    assert assigned_names("c{2} = 'a'") == ["c"]
    assert assigned_names("if x == 1") == []
    assert assigned_names("for k = 1:n") == ["k"]
    assert assigned_names("y <= 3") == []
    assert assigned_names("y ~= 3") == []
    assert assigned_names("disp(x)") == []
    assert assigned_names("[a b] = deal(1, 2)") == ["a", "b"]


def test_multiline_matrix_literal_is_one_statement():
    st = split_statements("T = [1 2;\n     3 4;\n     5 6];\nx = 1;")
    assert len(st) == 2 and st[0].assigns == ["T"] and st[1].line == 4
    assert st[0].text == "T = [1 2;\n     3 4;\n     5 6]"


def test_multiline_cell_literal():
    st = split_statements("c = {'a', ...\n 'b'\n 'c'};")
    assert len(st) == 1 and st[0].assigns == ["c"]
