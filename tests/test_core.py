"""Tests for climplicit.core — CLI derivation from class definitions."""

from __future__ import annotations

import pytest
from climplicit import command, tool

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def run(cls, argv):
    """Run a tool and return captured stdout, or raise SystemExit for --help."""
    cls.main(argv)


def help_output(cls, argv, capsys):
    """Trigger --help and capture the printed output."""
    with pytest.raises(SystemExit):
        cls.main(argv + ["--help"])
    return capsys.readouterr().out


# ---------------------------------------------------------------------------
# Basic dispatch
# ---------------------------------------------------------------------------


class TestSingleCommand:
    def test_positional_and_optional(self, capsys):
        @tool("greet")
        class Greet:
            @classmethod
            @command
            def hello(cls, name: str, loud: bool = False):
                print(f"{'HELLO' if loud else 'hello'} {name}")

        Greet.main(["world"])
        assert capsys.readouterr().out.strip() == "hello world"

        Greet.main(["world", "--loud"])
        assert capsys.readouterr().out.strip() == "HELLO world"

    def test_int_default(self, capsys):
        @tool("counter")
        class Counter:
            @classmethod
            @command
            def count(cls, label: str, n: int = 3):
                print(label * n)

        Counter.main(["x"])
        assert capsys.readouterr().out.strip() == "xxx"

        Counter.main(["x", "--n", "5"])
        assert capsys.readouterr().out.strip() == "xxxxx"

    def test_optional_none_type(self, capsys):
        @tool("opt-tool")
        class OptTool:
            @classmethod
            @command
            def run(cls, value: int | None = None):
                print(repr(value))

        OptTool.main([])
        assert "None" in capsys.readouterr().out

        OptTool.main(["--value", "42"])
        assert "42" in capsys.readouterr().out


class TestMultiCommand:
    def test_dispatch(self, capsys):
        @tool("multi")
        class Multi:
            @classmethod
            @command
            def foo(cls):
                print("foo")

            @classmethod
            @command
            def bar(cls):
                print("bar")

        Multi.main(["foo"])
        assert capsys.readouterr().out.strip() == "foo"

        Multi.main(["bar"])
        assert capsys.readouterr().out.strip() == "bar"

    def test_unknown_subcommand_exits(self):
        @tool("multi2")
        class Multi2:
            @classmethod
            @command
            def foo(cls):
                pass

        with pytest.raises(SystemExit):
            Multi2.main(["unknown"])


# ---------------------------------------------------------------------------
# @command decorator parameters
# ---------------------------------------------------------------------------


class TestDescs:
    def test_desc_appears_in_help(self, capsys):
        @tool("desc-tool")
        class DescTool:
            @classmethod
            @command(
                desc="Custom command description",
                descs={"name": "The person's name"},
            )
            def greet(cls, name: str):
                pass

        out = help_output(DescTool, [], capsys)
        assert "Custom command description" in out
        assert "The person's name" in out


class TestValues:
    def test_choices_list(self, capsys):
        @tool("choices-tool")
        class ChoicesTool:
            @classmethod
            @command(values={"mode": ["fast", "slow"]})
            def run(cls, mode: str, out: str = ""):
                print(mode, out)

        ChoicesTool.main(["fast"])
        assert "fast" in capsys.readouterr().out

    def test_choices_callable(self, capsys):
        OPTIONS = ["a", "b"]

        @tool("callable-choices")
        class CallableChoices:
            @classmethod
            @command(values={"opt": lambda: OPTIONS})
            def run(cls, opt: str):
                print(opt)

        CallableChoices.main(["a"])
        assert "a" in capsys.readouterr().out

    def test_invalid_choice_exits(self):
        @tool("bad-choice")
        class BadChoice:
            @classmethod
            @command(values={"mode": ["x", "y"]})
            def run(cls, mode: str):
                pass

        with pytest.raises(SystemExit):
            BadChoice.main(["z"])

    def test_choices_case_insensitive(self, capsys):
        @tool("case-choices")
        class CaseChoices:
            @classmethod
            @command(values={"mode": ["Fast", "Slow"]})
            def run(cls, mode: str):
                print(mode)

        CaseChoices.main(["FAST"])
        assert "fast" in capsys.readouterr().out


class TestValidators:
    def test_validator_passes(self, capsys):
        @tool("val-tool")
        class ValTool:
            @classmethod
            @command(validators={"n": lambda v: (v > 0, "must be positive")})
            def run(cls, n: int):
                print(n)

        ValTool.main(["5"])
        assert "5" in capsys.readouterr().out

    def test_validator_fails(self):
        @tool("val-fail")
        class ValFail:
            @classmethod
            @command(validators={"n": lambda v: (v > 0, "must be positive")})
            def run(cls, n: int):
                pass

        with pytest.raises(SystemExit):
            ValFail.main(["-1"])


class TestPseudos:
    def test_pseudo_changes_flag_name(self, capsys):
        @tool("pseudo-tool")
        class PseudoTool:
            @classmethod
            @command(pseudos={"input_file": "file"})
            def run(cls, input_file: str = "default"):
                print(input_file)

        PseudoTool.main(["--file", "myfile.txt"])
        assert "myfile.txt" in capsys.readouterr().out

    def test_pseudo_appears_in_help(self, capsys):
        @tool("pseudo-help")
        class PseudoHelp:
            @classmethod
            @command(pseudos={"input_file": "file"})
            def run(cls, input_file: str = "default"):
                pass

        out = help_output(PseudoHelp, [], capsys)
        assert "--file" in out
        assert "--input-file" not in out


class TestShorts:
    def test_short_flag(self, capsys):
        @tool("short-tool")
        class ShortTool:
            @classmethod
            @command(shorts={"output": "o"})
            def run(cls, output: str = "default"):
                print(output)

        ShortTool.main(["-o", "result.txt"])
        assert "result.txt" in capsys.readouterr().out


class TestHides:
    def test_hidden_param_absent_from_help(self, capsys):
        @tool("hide-tool")
        class HideTool:
            @classmethod
            @command(hides=["debug"])
            def run(cls, name: str, debug: bool = False):
                print(name, debug)

        out = help_output(HideTool, [], capsys)
        assert "--debug" not in out

    def test_hidden_param_still_has_default(self, capsys):
        @tool("hide-default")
        class HideDefault:
            @classmethod
            @command(hides=["verbose"])
            def run(cls, name: str, verbose: bool = False):
                print(name, verbose)

        HideDefault.main(["world"])
        assert "world False" in capsys.readouterr().out


class TestDesc:
    def test_desc_overrides_docstring(self, capsys):
        @tool("desc-override")
        class DescOverride:
            @classmethod
            @command(desc="Override desc")
            def run(cls, x: str = "a"):
                pass

        out = help_output(DescOverride, [], capsys)
        assert "Override desc" in out

    def test_desc_multiline(self, capsys):
        @tool("multiline-desc")
        class MultilineDesc:
            @classmethod
            @command(desc="Line one.\n\nLine two.")
            def run(cls, x: str = "a"):
                pass

        out = help_output(MultilineDesc, [], capsys)
        assert "Line one." in out
        assert "Line two." in out


# ---------------------------------------------------------------------------
# Resolver / plugin pattern
# ---------------------------------------------------------------------------


class TestResolvers:
    @pytest.fixture(autouse=True)
    def setup(self):
        BACKENDS = ["fast", "slow"]

        class Backend:
            @classmethod
            def get(cls, name):
                return {"fast": FastBackend, "slow": SlowBackend}[name]

        class FastBackend(Backend):
            @classmethod
            @command(descs={"threads": "Thread count"})
            def cli_params(cls, threads: int = 4): ...

        class SlowBackend(Backend):
            @classmethod
            @command()
            def cli_params(cls, retries: int = 1): ...

        @tool("resolver-tool")
        class ResolverTool:
            @classmethod
            @command(
                values={"backend": lambda: BACKENDS},
                resolvers={"backend": (Backend.get, "cli_params")},
            )
            def run(cls, backend: str, file_in: str, **kwargs):
                print(backend, file_in, kwargs)

        self.cls = ResolverTool

    def test_base_dispatch(self, capsys):
        self.cls.main(["fast", "input.txt"])
        out = capsys.readouterr().out
        assert "fast" in out
        assert "input.txt" in out

    def test_plugin_kwargs_passed(self, capsys):
        self.cls.main(["fast", "input.txt", "--threads", "8"])
        assert "8" in capsys.readouterr().out

    def test_resolver_help_shows_plugin_params(self, capsys):
        out = help_output(self.cls, ["fast"], capsys)
        assert "--threads" in out
        assert "--retries" not in out

    def test_resolver_help_hides_base_param_from_plugin(self, capsys):
        BACKENDS2 = ["only"]

        class B2:
            @classmethod
            def get(cls, name):
                return Plugin2

        class Plugin2(B2):
            @classmethod
            @command(hides=["file_in"])
            def cli_params(cls): ...

        @tool("hider-tool")
        class HiderTool:
            @classmethod
            @command(
                values={"backend": lambda: BACKENDS2},
                resolvers={"backend": (B2.get, "cli_params")},
            )
            def run(cls, backend: str, file_in: str = "x", **kwargs):
                pass

        out = help_output(HiderTool, ["only"], capsys)
        assert "--file-in" not in out

    def test_invalid_resolver_choice_exits(self):
        with pytest.raises(SystemExit):
            self.cls.main(["unknown", "input.txt"])


class TestIgnores:
    def test_base_wins_for_ignored_param(self, capsys):
        class Backend:
            @classmethod
            def get(cls, name):
                return PluginIgnore

        class PluginIgnore(Backend):
            @classmethod
            @command(ignores=["level"], descs={"level": "plugin level"})
            def cli_params(cls, level: int = 99): ...

        @tool("ignores-tool")
        class IgnoresTool:
            @classmethod
            @command(
                values={"backend": ["x"]},
                resolvers={"backend": (Backend.get, "cli_params")},
                descs={"level": "base level"},
            )
            def run(cls, backend: str, level: int = 1, **kwargs):
                print(level)

        out = help_output(IgnoresTool, ["x"], capsys)
        assert "base level" in out
        assert "plugin level" not in out


# ---------------------------------------------------------------------------
# Help rendering
# ---------------------------------------------------------------------------


class TestHelp:
    def test_usage_line(self, capsys):
        @tool("usage-tool")
        class UsageTool:
            @classmethod
            @command
            def run(cls, name: str, count: int = 1):
                pass

        out = help_output(UsageTool, [], capsys)
        assert "usage: usage-tool name [options]" in out

    def test_kebab_in_usage(self, capsys):
        @tool("kebab-tool")
        class KebabTool:
            @classmethod
            @command
            def run(cls, file_in: str, max_count: int = 5):
                pass

        out = help_output(KebabTool, [], capsys)
        assert "file-in" in out
        assert "file_in" not in out
        assert "--max-count" in out

    def test_multi_command_help(self, capsys):
        @tool("multi-help-tool", desc="Multi description")
        class MultiHelpTool:
            @classmethod
            @command
            def alpha(cls):
                pass

            @classmethod
            @command
            def beta(cls):
                pass

        MultiHelpTool.main(["--help"])
        out = capsys.readouterr().out
        assert "alpha" in out
        assert "beta" in out
        assert "Multi description" in out
        assert "│" in out

    def test_subcommand_help(self, capsys):
        @tool("sub-help-tool")
        class SubHelpTool:
            @classmethod
            @command(desc="Alpha help", descs={"x": "The x value"})
            def alpha(cls, x: str, y: int = 0):
                pass

            @classmethod
            @command
            def beta(cls):
                pass

        out = help_output(SubHelpTool, ["alpha"], capsys)
        assert "Alpha help" in out
        assert "The x value" in out
        assert "--y" in out

    def test_resolver_extra_options_group(self, capsys):
        class B:
            @classmethod
            def get(cls, _name):
                return P

        class P(B):
            @classmethod
            @command(descs={"workers": "Thread count"})
            def cli_params(cls, workers: int = 2): ...

        @tool("extra-opts-tool")
        class ExtraOptsTool:
            @classmethod
            @command(
                values={"backend": ["p"]},
                resolvers={"backend": (B.get, "cli_params")},
            )
            def run(cls, backend: str, **kwargs):
                pass

        out = help_output(ExtraOptsTool, ["p"], capsys)
        assert "extra options" in out
        assert "--workers" in out


# ---------------------------------------------------------------------------
# Tool-level features
# ---------------------------------------------------------------------------


class TestToolDecorator:
    def test_desc_from_class_docstring(self, capsys):
        @tool("docstring-tool")
        class DocstringTool:
            """Description from docstring."""

            @classmethod
            @command
            def run(cls): ...

        out = help_output(DocstringTool, [], capsys)
        assert "Description from docstring." in out

    def test_desc_kwarg_overrides_docstring(self, capsys):
        @tool("kwarg-desc-tool", desc="Kwarg wins")
        class KwargDescTool:
            """Docstring loses."""

            @classmethod
            @command
            def run(cls): ...

        out = help_output(KwargDescTool, [], capsys)
        assert "Kwarg wins" in out
        assert "Docstring loses." not in out

    def test_registry_populated(self):
        from climplicit import REGISTRY

        @tool("registry-test-tool")
        class RegistryTestTool:
            @classmethod
            @command
            def run(cls): ...

        assert "registry-test-tool" in REGISTRY
        assert REGISTRY["registry-test-tool"]["cls"] is RegistryTestTool

    def test_instance_method_dispatch(self, capsys):
        @tool("instance-tool")
        class InstanceTool:
            @command
            def greet(self, name: str):
                print(f"hi {name}")

        InstanceTool.main(["world"])
        assert "hi world" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# VAR_POSITIONAL / remainder forwarding
# ---------------------------------------------------------------------------


class TestRemainder:
    def test_remainder_forwarded(self, capsys):
        @tool("remainder-tool")
        class RemainderTool:
            @classmethod
            @command
            def run(cls, name: str, *args):
                print(name, list(args))

        RemainderTool.main(["world", "--", "--verbose", "--output", "file.txt"])
        out = capsys.readouterr().out
        assert "world" in out
        assert "--verbose" in out
        assert "--output" in out
        assert "file.txt" in out

    def test_remainder_empty(self, capsys):
        @tool("remainder-empty-tool")
        class RemainderEmptyTool:
            @classmethod
            @command
            def run(cls, name: str, *args):
                print(name, list(args))

        RemainderEmptyTool.main(["world"])
        out = capsys.readouterr().out
        assert "world" in out
        assert "[]" in out

    def test_remainder_in_usage(self, capsys):
        @tool("remainder-usage-tool")
        class RemainderUsageTool:
            @classmethod
            @command
            def run(cls, name: str, *args):
                pass

        out = help_output(RemainderUsageTool, [], capsys)
        assert "[-- ...]" in out
