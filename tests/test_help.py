"""Help rendering."""

import pytest

from climplicit import core


@pytest.mark.parametrize(
    "signature, usage",
    [
        ("self, name: str, count: int = 1", "usage: t name [options]"),
        ("self, file_in: str", "usage: t file-in [options]"),
        ("self, xs: list[str]", "usage: t xs... [options]"),
        ("self, name: str, *args", "usage: t name [options] [-- ...]"),
    ],
)
def test_usage_line(make_tool, help_of, signature, usage):
    namespace = {}
    exec(f"def command({signature}): pass", namespace)
    assert usage in help_of(make_tool(namespace["command"]))


def test_flags_are_kebab_case(make_tool, help_of):
    def command(self, max_count: int = 5): ...

    out = help_of(make_tool(command))
    assert "--max-count INT" in out and "max_count" not in out


@pytest.mark.parametrize("name", ["x", "a_parameter_with_a_very_long_name"])
def test_description_wraps_in_its_column(make_tool, help_of, monkeypatch, name):
    monkeypatch.setattr(core.console, "_width", 50)
    namespace = {}
    exec(f"def command(self, {name}): pass", namespace)

    out = help_of(make_tool(namespace["command"], descs={name: "word " * 20}))

    lines = [line for line in out.splitlines() if "word" in line]
    assert len(lines) > 1
    for line in lines:
        assert len(line.rstrip()) <= 50
        assert line[29] == " " and line[30:].startswith("word")
