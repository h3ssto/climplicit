"""Shared fixtures: build a tool from one function, and run it."""

import pytest

from climplicit import command, core, tool


@pytest.fixture(autouse=True)
def fixed_width(monkeypatch):
    """Keep help output independent of the terminal the tests run in."""
    monkeypatch.setattr(core.console, "_width", 100)


@pytest.fixture
def make_tool():
    """``make_tool(fn, **command_options)``: a tool ``t`` with *fn* as its command."""

    def make(fn, **options):
        return tool("t")(type("T", (), {"run": command(**options)(fn)}))

    return make


@pytest.fixture
def run(capsys):
    """``run(cls, *argv)``: what the tool printed."""

    def run(cls, *argv):
        cls.main(list(argv))
        return capsys.readouterr().out.strip()

    return run


@pytest.fixture
def help_of(capsys):
    """``help_of(cls, *argv)``: the help shown for ``argv --help``."""

    def help_of(cls, *argv):
        with pytest.raises(SystemExit) as exit_info:
            cls.main([*argv, "--help"])
        assert exit_info.value.code == 0
        return capsys.readouterr().out

    return help_of


@pytest.fixture
def error_of(capsys):
    """``error_of(cls, *argv)``: the message of the usage error that *argv* causes."""

    def error_of(cls, *argv):
        with pytest.raises(SystemExit) as exit_info:
            cls.main(list(argv))
        assert exit_info.value.code == 2
        return capsys.readouterr().err

    return error_of
