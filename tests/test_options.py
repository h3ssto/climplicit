"""What @command adds to a signature: choices, names, rules."""

import pytest


def echo(self, mode: str = "fast"):
    print(mode)


@pytest.mark.parametrize("values", [["Fast", "Slow"], lambda: ["fast", "slow"]])
def test_choices_are_case_insensitive_and_lowercased(make_tool, run, error_of, values):
    cls = make_tool(echo, values={"mode": values})
    assert run(cls, "--mode", "SLOW") == "slow"
    assert "choose from: fast, slow" in error_of(cls, "--mode", "medium")


def test_type_as_values(make_tool, run):
    def command(self, n=None):
        print(repr(n))

    assert run(make_tool(command, values={"n": int}), "-n", "3") == "3"


@pytest.mark.parametrize(
    "options, argv",
    [
        ({"pseudos": {"input_file": "file"}}, ["--file", "x"]),
        ({"shorts": {"input_file": "i"}}, ["-i", "x"]),
        ({"shorts": {"input_file": "i"}}, ["--input-file", "x"]),
    ],
)
def test_flag_names(make_tool, run, options, argv):
    def command(self, input_file: str = ""):
        print(input_file)

    assert run(make_tool(command, **options), *argv) == "x"


def test_pseudo_replaces_the_name(make_tool, help_of):
    def command(self, input_file: str = ""): ...

    out = help_of(make_tool(command, pseudos={"input_file": "file"}))
    assert "--file" in out and "--input-file" not in out


def test_hides(make_tool, run, help_of):
    def command(self, debug: bool = False):
        print(debug)

    cls = make_tool(command, hides=["debug"])
    assert "--debug" not in help_of(cls)
    assert run(cls) == "False"


def test_descs_and_metavars(make_tool, help_of):
    def command(self, name: str, level: int = 1): ...

    cls = make_tool(command, descs={"name": "Who it is", "level": "How deep"}, metavars={"level": "DEPTH"})
    out = help_of(cls)
    for text in ("Who it is", "--level DEPTH", "How deep  [1]"):
        assert text in out


def positive(value):
    if value < 1:
        raise ValueError("must be positive")


@pytest.mark.parametrize("validator", [lambda v: (v > 0, "must be positive"), positive])
def test_validator(make_tool, run, error_of, validator):
    def command(self, n: int):
        print(n)

    cls = make_tool(command, validators={"n": validator})
    assert run(cls, "5") == "5"
    assert "must be positive" in error_of(cls, "0")


def test_validators_and_choices_apply_per_item(make_tool, run, error_of):
    def command(self, xs: list[str]):
        print(xs)

    cls = make_tool(command, values={"xs": ["a", "b"]}, validators={"xs": lambda v: (v != "b", "no b")})
    assert run(cls, "A", "a") == "['a', 'a']"
    assert "choose from" in error_of(cls, "c")
    assert "no b" in error_of(cls, "a", "b")


def exclusive(quiet, loud):
    return not (quiet and loud), "pick one"


def exclusive_raising(quiet, loud):
    if quiet and loud:
        raise ValueError("pick one")


@pytest.mark.parametrize("check", [exclusive, exclusive_raising])
def test_check_across_parameters(make_tool, run, error_of, check):
    def command(self, quiet: bool = False, loud: bool = False):
        print("ran")

    cls = make_tool(command, checks=[check])
    assert run(cls, "--loud") == "ran"
    assert "pick one" in error_of(cls, "--loud", "--quiet")


def test_check_sees_the_whole_list_and_none(make_tool, run, error_of):
    def command(self, xs: list[str] = None):
        print(xs)

    cls = make_tool(command, checks=[lambda xs: (xs != ["a", "b"], "not together")])
    assert run(cls) == "None"
    assert run(cls, "--xs", "a") == "['a']"
    assert "not together" in error_of(cls, "--xs", "a", "b")


def test_check_with_unknown_name(make_tool):
    def command(self, quiet: bool = False): ...

    with pytest.raises(TypeError, match="qiet"):
        make_tool(command, checks=[lambda qiet: None]).main([])
