"""@tool: registration, subcommands, descriptions, errors."""

import pytest

from climplicit import REGISTRY, command, tool


def test_registry(make_tool):
    cls = make_tool(lambda self: None)
    assert REGISTRY["t"]["cls"] is cls
    assert REGISTRY["t"]["entry_point"] == f"{cls.__module__}:{cls.__qualname__}.main"


def test_instance_method(run):
    @tool("t")
    class T:
        @command
        def greet(self, name: str):
            print(name)

    assert run(T, "world") == "world"


def test_class_method(run):
    @tool("t")
    class T:
        @classmethod
        @command
        def greet(cls, name: str):
            print(name)

    assert run(T, "world") == "world"


@pytest.fixture
def multi():
    @tool("multi", desc="Multi description")
    class Multi:
        @command(desc="Alpha help")
        def alpha(self, x: int = 0):
            print("alpha", x)

        @command
        def beta_gamma(self):
            """Beta help"""
            print("beta")

    return Multi


@pytest.mark.parametrize(
    "argv, expected", [(["alpha"], "alpha 0"), (["alpha", "--x", "1"], None), (["beta-gamma"], "beta")]
)
def test_subcommand_dispatch(run, error_of, multi, argv, expected):
    if expected is None:  # a one-letter parameter has no long flag
        assert "--x" in error_of(multi, *argv)
    else:
        assert run(multi, *argv) == expected


@pytest.mark.parametrize("argv", [[], ["--help"]])
def test_overview_lists_subcommands(run, multi, argv):
    out = run(multi, *argv)
    for text in ("Multi description", "alpha", "beta-gamma", "Alpha help", "Beta help"):
        assert text in out


def test_subcommand_help(help_of, multi):
    out = help_of(multi, "alpha")
    assert "usage: multi alpha [options]" in out
    assert "Alpha help" in out


def test_unknown_subcommand(error_of, multi):
    assert "invalid choice" in error_of(multi, "delta")


@pytest.mark.parametrize(
    "tool_desc, docstring, command_options, shown, not_shown",
    [
        (None, "From the class.", {}, "From the class.", None),
        ("From tool().", "From the class.", {}, "From tool().", "From the class."),
        ("From tool().", None, {"desc": "From command()."}, "From command().", "From tool()."),
    ],
)
def test_description_precedence(help_of, tool_desc, docstring, command_options, shown, not_shown):
    body = {"__doc__": docstring, "run": command(**command_options)(lambda self: None)}
    out = help_of(tool("t", desc=tool_desc)(type("T", (), body)))
    assert shown in out
    assert not_shown is None or not_shown not in out


@pytest.mark.parametrize("options, shown", [({}, "From the method."), ({"desc": "Given."}, "Given.")])
def test_command_desc_overrides_method_docstring(make_tool, help_of, options, shown):
    def run(self):
        """From the method."""

    out = help_of(make_tool(run, **options))
    assert shown in out
    assert ("From the method." in out) == (not options)


def test_multiline_desc(make_tool, help_of):
    out = help_of(make_tool(lambda self: None, desc="Line one.\n\nLine two."))
    assert "Line one." in out and "Line two." in out


def test_exception_in_command(make_tool, capsys):
    def run(self):
        raise RuntimeError("kaput")

    with pytest.raises(SystemExit) as exit_info:
        make_tool(run).main([])
    assert exit_info.value.code == 1
    assert "Error: kaput" in capsys.readouterr().out
