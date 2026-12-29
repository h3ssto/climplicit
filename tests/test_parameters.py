"""How signatures become arguments: types, defaults, lists, flag names."""

from __future__ import annotations

from pathlib import Path

import pytest


def greet(self, name: str, loud: bool = False, quiet: bool = True):
    print(name, loud, quiet)


@pytest.mark.parametrize(
    "argv, expected",
    [(["n"], "n False True"), (["n", "--loud"], "n True True"), (["--quiet", "n"], "n False False")],
)
def test_positionals_and_bool_flags(make_tool, run, argv, expected):
    assert run(make_tool(greet), *argv) == expected


def typed(self, path: Path, count: int = 3, ratio=0.5, note: str | None = None):
    print(type(path).__name__, repr(count), repr(ratio), repr(note))


@pytest.mark.parametrize(
    "argv, expected",
    [
        (["p"], "PosixPath 3 0.5 None"),
        (["p", "--count", "5", "--ratio", "2", "--note", "x"], "PosixPath 5 2.0 'x'"),
    ],
)
def test_types_from_annotations_and_defaults(make_tool, run, argv, expected):
    assert run(make_tool(typed), *argv) == expected


def test_invalid_value(make_tool, error_of):
    assert "invalid int value" in error_of(make_tool(typed), "p", "--count", "ten")


@pytest.mark.parametrize(
    "arg, expected", [("true", "True"), ("yes", "True"), ("1", "True"), ("False", "False"), ("no", "False"), ("0", "False")]
)
def test_required_bool_parses_its_value(make_tool, run, arg, expected):
    def command(self, flag: bool):
        print(flag)

    assert run(make_tool(command), arg) == expected


def test_required_bool_rejects_other_values(make_tool, error_of):
    def command(self, flag: bool): ...

    assert "choose from" in error_of(make_tool(command), "maybe")


@pytest.mark.parametrize(
    "argv, expected",
    [(["a"], "['a'] None"), (["a", "b", "--ys", "1"], "['a', 'b'] [1]"), (["a", "--ys", "1", "2"], "['a'] [1, 2]")],
)
def test_lists(make_tool, run, argv, expected):
    def command(self, xs: list[str], ys: list[int] | None = None):
        print(xs, ys)

    assert run(make_tool(command), *argv) == expected


@pytest.mark.parametrize(
    "argv, message",
    [([], "required: xs"), (["a", "--ys"], "--ys: expected at least one argument")],
)
def test_lists_need_a_value(make_tool, error_of, argv, message):
    def command(self, xs: list[str], ys: list[int] | None = None): ...

    assert message in error_of(make_tool(command), *argv)


@pytest.mark.parametrize(
    "argv, options, expected",
    [
        (["-t", "3"], {}, "3"),
        (["-t3"], {}, "3"),
        (["-t", "3"], {"longs": {"t": "strength"}}, "3"),
        (["--strength", "3"], {"longs": {"t": "strength"}}, "3"),
        (["-s", "3"], {"shorts": {"t": "s"}}, "3"),
    ],
)
def test_one_letter_names(make_tool, run, argv, options, expected):
    def command(self, t: int = 2):
        print(t)

    assert run(make_tool(command, **options), *argv) == expected


def test_one_letter_names_have_no_long_flag(make_tool, error_of):
    def command(self, t: int = 2, v: bool = False): ...

    for argv in (["--t", "3"], ["--v"]):
        assert "unrecognized" in error_of(make_tool(command), *argv)


@pytest.mark.parametrize("argv", [["--progres"], ["--lin", "3"]])
def test_no_abbreviations(make_tool, error_of, argv):
    def command(self, progress: bool = False, lines: int = 1): ...

    assert "unrecognized" in error_of(make_tool(command), *argv)


@pytest.mark.parametrize(
    "name, options",
    [("h", {}), ("help", {}), ("height", {"shorts": {"height": "h"}})],
)
def test_clash_with_help_flag(make_tool, name, options):
    namespace = {}
    exec(f"def command(self, {name}: int = 1): pass", namespace)
    with pytest.raises(TypeError, match="taken by the help flag"):
        make_tool(namespace["command"], **options).main([])


def test_positional_may_be_named_h(make_tool, run):
    def command(self, h: int):
        print(h)

    assert run(make_tool(command), "3") == "3"
