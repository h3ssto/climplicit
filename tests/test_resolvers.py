"""Options that depend on a choice."""

import pytest

from climplicit import command


class Fast:
    @classmethod
    @command(desc="The fast one", descs={"threads": "Thread count"})
    def options(cls, threads: int = 4): ...


class Slow:
    @classmethod
    @command
    def options(cls, retries: int = 1): ...


BACKENDS = {"fast": Fast, "slow": Slow}


def backend_run(self, backend: str, file_in: str, out: str = None, loud: bool = False, **kwargs):
    print(backend, file_in, out, loud, kwargs)


@pytest.fixture
def cls(make_tool):
    return make_tool(
        backend_run,
        values={"backend": list(BACKENDS)},
        resolvers={"backend": (BACKENDS.get, "options")},
    )


@pytest.fixture
def resolving(make_tool):
    """``resolving(plugin, fn, **options)``: a tool where the choice "p" selects *plugin*."""

    def resolving(plugin, fn, **options):
        return make_tool(fn, resolvers={"kind": ({"p": plugin}.get, "options")}, **options)

    return resolving


@pytest.mark.parametrize(
    "argv",
    [
        ["fast", "f", "--out", "o", "--threads", "8", "--loud"],
        ["--out", "o", "fast", "f", "--threads", "8", "--loud"],
        ["--loud", "--out=o", "FAST", "--threads", "8", "f"],
    ],
)
def test_resolves_wherever_the_commands_options_are(cls, run, argv):
    assert run(cls, *argv) == "fast f o True {'threads': 8}"


def test_option_value_equal_to_a_choice(cls, run):
    assert run(cls, "--out", "slow", "fast", "f") == "fast f slow False {'threads': 4}"


@pytest.mark.parametrize(
    "argv, message",
    [
        (["--threads=2", "fast", "f"], "--threads is an option of fast and must come after it"),
        (["--threads", "2", "fast", "f"], "--threads; options of a backend must come after it"),
        (["--out", "o", "medium", "f"], "choose from: fast, slow"),
        (["slow", "f", "--threads", "2"], "unrecognized arguments: --threads"),
        (["fast", "f", "--out"], "t fast: error: argument --out: expected one argument"),
    ],
)
def test_usage_errors(cls, error_of, argv, message):
    assert message in error_of(cls, *argv)


def test_help_of_a_choice(cls, help_of):
    out = help_of(cls, "fast")
    for text in ("usage: t fast file-in [options]", "The fast one", "extra options", "--threads", "Thread count"):
        assert text in out
    assert "--retries" not in out


def test_resolver_on_a_flag(make_tool, run):
    def command_(self, backend: str = "fast", **kwargs):
        print(backend, kwargs)

    cls = make_tool(command_, resolvers={"backend": (BACKENDS.get, "options")})
    assert run(cls, "--threads", "3") == "fast {'threads': 3}"
    assert run(cls, "--backend", "slow", "--retries", "4") == "slow {'retries': 4}"


class NoMethod:
    pass


class NotACommand:
    def options(self): ...


@pytest.mark.parametrize("resolver", [lambda _: NoMethod, lambda _: NotACommand, {}.__getitem__])
def test_choice_without_options(make_tool, run, resolver):
    def command_(self, kind: str):
        print(kind)

    assert run(make_tool(command_, resolvers={"kind": (resolver, "options")}), "x") == "x"


def test_positional_list_with_resolver(resolving, run):
    def command_(self, kind: str, xs: list[str], **kwargs):
        print(kind, xs, kwargs)

    assert run(resolving(Fast, command_), "p", "a", "b", "--threads", "2") == "p ['a', 'b'] {'threads': 2}"


@pytest.mark.parametrize("hidden_by", ["hides", "cli_excludes"])
def test_resolved_class_drops_a_parameter_of_the_command(resolving, run, help_of, hidden_by):
    class Plugin:
        cli_excludes = ["level"] if hidden_by == "cli_excludes" else []

        @classmethod
        @command(hides=["level"] if hidden_by == "hides" else [])
        def options(cls): ...

    def command_(self, kind: str, level: int = 3, **kwargs):
        print(level)

    cls = resolving(Plugin, command_)
    assert "--level" not in help_of(cls, "p")
    assert run(cls, "p") == "3"


@pytest.mark.parametrize("ignores, expected", [([], "plugin 99"), (["level"], "base 1")])
def test_parameter_declared_on_both_sides(resolving, run, help_of, ignores, expected):
    class Plugin:
        @classmethod
        @command(ignores=ignores, descs={"level": "plugin"})
        def options(cls, level: int = 99): ...

    def command_(self, kind: str, level: int = 1, **kwargs):
        print("base" if level == 1 else "plugin", level)

    cls = resolving(Plugin, command_, descs={"level": "base"})
    assert f"{expected.split()[0]}  [" in help_of(cls, "p")
    assert run(cls, "p") == expected


def test_check_of_the_resolved_class(resolving, run, error_of):
    class Plugin:
        @classmethod
        @command(checks=[lambda level, name: (level > 0, f"bad level for {name}")])
        def options(cls, level: int = 1): ...

    def command_(self, kind: str, name: str, **kwargs):
        print(name)

    cls = resolving(Plugin, command_, checks=[lambda name: (name != "x", "bad name")])
    assert run(cls, "p", "n") == "n"
    assert "bad name" in error_of(cls, "p", "x")
    assert "bad level for n" in error_of(cls, "p", "n", "--level", "0")


def test_check_skipped_for_excluded_parameter(resolving, run):
    class Plugin:
        cli_excludes = ["quiet"]

        @classmethod
        @command
        def options(cls): ...

    def command_(self, kind: str, quiet: bool = False, **kwargs):
        print(quiet)

    assert run(resolving(Plugin, command_, checks=[lambda quiet: (False, "never")]), "p") == "False"
