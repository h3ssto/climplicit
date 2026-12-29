"""Commands with *args, plain and verbatim."""

import pytest

from climplicit import command


def wrapper(self, program: str, loud: bool = False, *rest):
    print(program, loud, list(rest))


@pytest.fixture
def plain(make_tool):
    return make_tool(wrapper)


@pytest.fixture
def verbatim(make_tool):
    return make_tool(wrapper, verbatim=True)


@pytest.mark.parametrize(
    "argv, expected",
    [
        (["n"], "n False []"),
        (["n", "x", "--loud", "y"], "n True ['x', 'y']"),
        (["n", "a", "--output", "f", "--loud", "b"], "n True ['a', '--output', 'f', 'b']"),
        (["n", "--lou", "--loud", "--", "--loud", "--", "-h"], "n True ['--lou', '--loud', '--', '-h']"),
    ],
)
def test_declared_options_are_taken_until_the_separator(plain, run, argv, expected):
    assert run(plain, *argv) == expected


@pytest.mark.parametrize(
    "rest",
    [[], ["-h"], ["--help"], ["--loud"], ["--", "a b", "--", "-x"], ["a", "--loud=1"]],
)
def test_verbatim_forwards_everything_after_the_positionals(verbatim, run, rest):
    assert run(verbatim, "ls", *rest) == f"ls False {rest}"


def test_verbatim_own_options_come_first(verbatim, run, error_of):
    assert run(verbatim, "--loud", "ls", "--loud") == "ls True ['--loud']"
    assert "unrecognized arguments: --quiet" in error_of(verbatim, "--quiet", "ls")


@pytest.mark.parametrize("argv", [[], ["--loud"], ["--help", "ls"], ["-h"]])
def test_verbatim_own_help_before_the_positionals(verbatim, help_of, argv):
    # help_of appends --help
    assert "usage: t [options] program [args...]" in help_of(verbatim, *argv)


@pytest.mark.parametrize(
    "argv, expected",
    [
        (["-n", "3", "x", "-n", "4"], "3 ['x', '-n', '4']"),
        (["--other", "-h"], "0 ['--other', '-h']"),
        (["--", "-n"], "0 ['-n']"),
        ([], "0 []"),
    ],
)
def test_verbatim_without_positionals(make_tool, run, argv, expected):
    def command_(self, n: int = 0, *rest):
        print(n, list(rest))

    assert run(make_tool(command_, verbatim=True), *argv) == expected


def test_args_are_described(make_tool, help_of):
    def command_(self, *rest): ...

    assert "Passed on" in help_of(make_tool(command_, descs={"rest": "Passed on"}))


@pytest.mark.parametrize("base_takes_args", [False, True])
def test_args_with_a_resolved_class(make_tool, run, base_takes_args):
    class Plugin:
        @classmethod
        @command
        def options(cls, *rest): ...

    def only_plugin(self, kind: str, loud: bool = False, **kwargs):
        print(loud, kwargs["rest"])

    def both(self, kind: str, loud: bool = False, *rest, **kwargs):
        print(loud, list(rest))

    fn = both if base_takes_args else only_plugin
    cls = make_tool(fn, resolvers={"kind": (lambda _: Plugin, "options")})
    assert run(cls, "p", "-x", "--loud", "--", "--loud") == "True ['-x', '--loud']"
