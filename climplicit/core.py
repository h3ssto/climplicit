from __future__ import annotations

import argparse as _argparse
import inspect
import os
import sys
from argparse import ArgumentParser, RawDescriptionHelpFormatter, SUPPRESS
from pathlib import Path
from typing import Any, get_type_hints

from rich.console import Console
from rich.markdown import Markdown
from rich.text import Text
from rich.theme import Theme

class _Blockquote:
    """Renders a renderable with a dim '│ ' prefix on every line — no Panel overhead."""

    def __init__(self, renderable):
        self._renderable = renderable

    def __rich_console__(self, console, options):
        from rich.segment import Segment
        bar = Segment("│ ", console.get_style("dim"))
        child_options = options.update(width=options.max_width - 2)
        first_on_line = True
        for segment in console.render(self._renderable, child_options):
            if first_on_line:
                yield bar
                first_on_line = False
            yield segment
            if "\n" in segment.text:
                first_on_line = True


console = Console(theme=Theme({
    "cli.flag.short": "cyan",
    "cli.flag.long": "bold cyan",
    "cli.metavar": "dim",
    "cli.positional": "bold cyan",
    "cli.section": "bold",
    "cli.prog": "bold cyan",
}))

_COMMAND_ATTR = "_climplicit_command"
_COMMAND_DESCS_ATTR = "_climplicit_descs"
_COMMAND_VALUES_ATTR = "_climplicit_values"
_COMMAND_PSEUDOS_ATTR = "_climplicit_pseudos"
_COMMAND_VALIDATORS_ATTR = "_climplicit_validators"
_COMMAND_SHORTS_ATTR = "_climplicit_shorts"
_COMMAND_RESOLVERS_ATTR = "_climplicit_resolvers"
_COMMAND_IGNORES_ATTR = "_climplicit_ignores"
_COMMAND_DESC_ATTR = "_climplicit_cmd_desc"
_COMMAND_HIDE_ATTR = "_climplicit_hide"
_CLI_NAME_ATTR = "_climplicit_name"
_CLI_DESC_ATTR = "_climplicit_desc"

# { tool-name: { "cls", "desc", "entry_point" } }
REGISTRY: dict[str, dict[str, Any]] = {}


def command(
    fn=None,
    *,
    desc: str | None = None,
    descs: dict[str, str] | None = None,
    values: dict[str, Any] | None = None,
    pseudos: dict[str, str] | None = None,
    validators: dict[str, Any] | None = None,
    shorts: dict[str, str] | None = None,
    resolvers: dict[str, tuple] | None = None,
    ignores: list[str] | None = None,
    hides: list[str] | None = None,
):
    """Mark a method as a CLI subcommand.

    desc       — overrides the tool/class description in this command's help
    descs      — per-parameter help strings keyed by parameter name
    values     — per-parameter type or choices: a list, a type, or a callable() -> list
    pseudos    — per-parameter CLI-friendly name overrides (affects flag name and metavar)
    validators — per-parameter validator callables: fn(value) -> (bool, error_str)
    shorts     — per-parameter single-character shorthand flags (e.g. {"output": "o"})
    resolvers  — per-parameter (resolver_fn, method_name): enables choice-specific --help
    ignores    — base command params where the base definition wins over the plugin's
    hides      — params to suppress from help display (still parsed with their defaults)
    """
    def decorator(f):
        setattr(f, _COMMAND_ATTR, True)
        setattr(f, _COMMAND_DESC_ATTR, inspect.cleandoc(desc) if desc else None)
        setattr(f, _COMMAND_DESCS_ATTR, descs or {})
        setattr(f, _COMMAND_VALUES_ATTR, values or {})
        setattr(f, _COMMAND_PSEUDOS_ATTR, pseudos or {})
        setattr(f, _COMMAND_VALIDATORS_ATTR, validators or {})
        setattr(f, _COMMAND_SHORTS_ATTR, shorts or {})
        setattr(f, _COMMAND_RESOLVERS_ATTR, resolvers or {})
        setattr(f, _COMMAND_IGNORES_ATTR, set(ignores or []))
        setattr(f, _COMMAND_HIDE_ATTR, set(hides or []))
        return f
    return decorator(fn) if fn is not None else decorator


def tool(name: str, *, desc: str | None = None):
    """Class decorator: registers the class as a named CLI tool and injects main()."""
    def decorator(cls):
        resolved_desc = (inspect.cleandoc(desc) if desc else None) or inspect.getdoc(cls) or ""
        setattr(cls, _CLI_NAME_ATTR, name)
        setattr(cls, _CLI_DESC_ATTR, resolved_desc)

        def main(klass, argv=None):
            _run(klass, argv)
        main.__name__ = "main"
        main.__qualname__ = f"{cls.__qualname__}.main"
        main.__module__ = cls.__module__
        cls.main = classmethod(main)
        REGISTRY[name] = {
            "cls": cls,
            "desc": resolved_desc,
            "entry_point": f"{cls.__module__}:{cls.__qualname__}.main",
        }
        return cls
    return decorator


def _find_source_root(cls) -> Path | None:
    module = sys.modules.get(cls.__module__)
    if not module or not hasattr(module, "__file__"):
        return None
    module_file = Path(module.__file__).resolve()
    for entry in sys.path:
        if not entry:
            continue
        try:
            module_file.relative_to(Path(entry).resolve())
            return Path(entry).resolve()
        except ValueError:
            continue
    return None


def _install_venv_script(name: str, cls) -> None:
    venv = os.environ.get("VIRTUAL_ENV")
    if not venv:
        return

    source_root = _find_source_root(cls)
    path_lines = ""
    if source_root:
        path_lines = (
            f'sys.path.insert(0, "{source_root.parent}")\n'
            f'sys.path.insert(0, "{source_root}")\n'
        )

    python = Path(venv) / "bin" / "python"
    script = Path(venv) / "bin" / name
    content = (
        f"#!{python}\n"
        f"import sys\n"
        f"{path_lines}"
        f"from {cls.__module__} import {cls.__qualname__}\n"
        f"if __name__ == '__main__':\n"
        f"    {cls.__qualname__}.main()\n"
    )
    if script.exists() and script.read_text() == content:
        return
    script.write_text(content)
    script.chmod(0o755)


def _is_command(fn) -> bool:
    return callable(fn) and getattr(fn, _COMMAND_ATTR, False)


def _snake_to_kebab(name: str) -> str:
    return name.replace("_", "-")


def _collect_commands(cls) -> dict[str, tuple[Any, bool]]:
    """Returns {method_name: (fn, is_classmethod)}."""
    result = {}
    for klass in reversed(cls.__mro__):
        for attr, val in klass.__dict__.items():
            if isinstance(val, classmethod) and _is_command(val.__func__):
                result[attr] = (val.__func__, True)
            elif _is_command(val):
                result[attr] = (val, False)
    return result


def _resolve_value_spec(spec) -> tuple:
    """Return (type_fn, choices | None) from a values spec entry."""
    from argparse import ArgumentTypeError

    if callable(spec) and not isinstance(spec, type):
        spec = spec()  # call to get the list

    if isinstance(spec, list):
        lower = [str(v).lower() for v in spec]
        def _choice(val):
            if val.lower() in lower:
                return val.lower()
            raise ArgumentTypeError(f"choose from: {', '.join(lower)}")
        return _choice, lower

    if isinstance(spec, type):
        return spec, None

    return str, None


def _infer_type(default):
    if default is None or default is inspect.Parameter.empty:
        return str
    return type(default)


def _add_param(
    parser: ArgumentParser,
    name: str,
    param: inspect.Parameter,
    hints: dict,
    descs: dict[str, str] | None = None,
    values: dict[str, Any] | None = None,
    pseudos: dict[str, str] | None = None,
    validators: dict[str, Any] | None = None,
    shorts: dict[str, str] | None = None,
    hides: set | None = None,
):
    from argparse import ArgumentTypeError

    hidden = name in (hides or set())
    hint = hints.get(name)
    default = None if param.default is inspect.Parameter.empty else param.default
    required = param.default is inspect.Parameter.empty

    args = getattr(hint, "__args__", None)
    if hint is not None and args and type(None) in args:
        hint = next(a for a in args if a is not type(None))
        required = False

    if hint is None:
        hint = _infer_type(default)

    spec = (values or {}).get(name)
    choices = None
    if spec is not None:
        hint, choices = _resolve_value_spec(spec)

    validator = (validators or {}).get(name)
    if validator is not None:
        inner = hint
        def _validated(val, _inner=inner, _v=validator):
            converted = _inner(val) if _inner is not str else val
            ok, err = _v(converted)
            if not ok:
                raise ArgumentTypeError(err)
            return converted
        _validated.__name__ = getattr(inner, "__name__", "value")
        hint = _validated

    pseudo = (pseudos or {}).get(name, name)
    kebab = _snake_to_kebab(pseudo)
    flag = f"--{kebab}"
    short = (shorts or {}).get(name)
    custom_help = (descs or {}).get(name, "")

    if required:
        meta = f"{kebab} {' | '.join(choices)}" if choices else kebab
        parser.add_argument(name, type=hint, metavar=meta, choices=choices, help=SUPPRESS if hidden else custom_help or None)
    elif hint is bool:
        flags = [f"-{short}", flag] if short else [flag]
        parser.add_argument(*flags, action="store_false" if default else "store_true", dest=name, default=bool(default), help=SUPPRESS if hidden else custom_help or None)
    else:
        flags = [f"-{short}", flag] if short else [flag]
        meta = " | ".join(choices) if choices else getattr(hint, "__name__", str(hint)).upper()
        default_hint = f"[{default!r}]"
        help_text = f"{custom_help}  {default_hint}" if custom_help else default_hint
        parser.add_argument(*flags, type=hint, default=default, metavar=meta, dest=name, help=SUPPRESS if hidden else help_text, choices=choices)


def _apply_compact_usage(parser: ArgumentParser) -> None:
    positionals = [
        _snake_to_kebab(a.dest)
        for a in parser._actions
        if not a.option_strings
    ]
    pos_str = (" " + " ".join(positionals)) if positionals else ""
    parser.usage = f"%(prog)s{pos_str} [options]"


def _build_params(parser: ArgumentParser, fn) -> None:
    hints = get_type_hints(fn)
    descs = getattr(fn, _COMMAND_DESCS_ATTR, {})
    values = getattr(fn, _COMMAND_VALUES_ATTR, {})
    pseudos = getattr(fn, _COMMAND_PSEUDOS_ATTR, {})
    validators = getattr(fn, _COMMAND_VALIDATORS_ATTR, {})
    shorts = getattr(fn, _COMMAND_SHORTS_ATTR, {})
    hides = getattr(fn, _COMMAND_HIDE_ATTR, set())
    for pname, param in inspect.signature(fn).parameters.items():
        if pname in ("self", "cls"):
            continue
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        _add_param(parser, pname, param, hints, descs, values, pseudos, validators, shorts, hides)


def _fill_merged_parser(parser: ArgumentParser, base_fn, plugin_fn, plugin_cls, skip_pname: str) -> None:
    """Add base params + plugin params to parser, applying exclude/ignore/override rules."""
    excludes = set(getattr(plugin_cls, "cli_excludes", []))
    ignores = getattr(plugin_fn, _COMMAND_IGNORES_ATTR, set())
    plugin_params = {
        pn for pn, pp in inspect.signature(plugin_fn).parameters.items()
        if pn not in ("self", "cls")
        and pp.kind not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
    }

    hints_b = get_type_hints(base_fn)
    descs_b = getattr(base_fn, _COMMAND_DESCS_ATTR, {})
    values_b = getattr(base_fn, _COMMAND_VALUES_ATTR, {})
    pseudos_b = getattr(base_fn, _COMMAND_PSEUDOS_ATTR, {})
    validators_b = getattr(base_fn, _COMMAND_VALIDATORS_ATTR, {})
    shorts_b = getattr(base_fn, _COMMAND_SHORTS_ATTR, {})
    hides_b = getattr(base_fn, _COMMAND_HIDE_ATTR, set())
    hides_p = getattr(plugin_fn, _COMMAND_HIDE_ATTR, set())

    for bpname, bparam in inspect.signature(base_fn).parameters.items():
        if bpname in ("self", "cls"):
            continue
        if bparam.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        if bpname == skip_pname or bpname in excludes:
            continue
        if bpname in plugin_params and bpname not in ignores:
            continue
        _add_param(parser, bpname, bparam, hints_b, descs_b, values_b, pseudos_b, validators_b, shorts_b, hides_b | hides_p)

    hints_p = get_type_hints(plugin_fn)
    descs_p = getattr(plugin_fn, _COMMAND_DESCS_ATTR, {})
    values_p = getattr(plugin_fn, _COMMAND_VALUES_ATTR, {})
    pseudos_p = getattr(plugin_fn, _COMMAND_PSEUDOS_ATTR, {})
    validators_p = getattr(plugin_fn, _COMMAND_VALIDATORS_ATTR, {})
    shorts_p = getattr(plugin_fn, _COMMAND_SHORTS_ATTR, {})

    extra = parser.add_argument_group("extra options")
    for ppname, ppparam in inspect.signature(plugin_fn).parameters.items():
        if ppname in ("self", "cls"):
            continue
        if ppparam.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        if ppname in ignores:
            continue
        _add_param(extra, ppname, ppparam, hints_p, descs_p, values_p, pseudos_p, validators_p, shorts_p, hides_p)


def _resolve_choices(spec) -> list | None:
    """Return lowercase choices list from a values spec entry, or None."""
    if spec is None:
        return None
    if isinstance(spec, list):
        return [str(c).lower() for c in spec]
    if callable(spec) and not isinstance(spec, type):
        return [str(c).lower() for c in spec()]
    return None


def _build_positionals_parser(fn) -> ArgumentParser:
    """Phase-1 parser: positionals only, used to resolve choices before building the full parser."""
    parser = ArgumentParser(add_help=False)
    values = getattr(fn, _COMMAND_VALUES_ATTR, {})
    for pname, param in inspect.signature(fn).parameters.items():
        if pname in ("self", "cls"):
            continue
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        if param.default is not inspect.Parameter.empty:
            continue
        choices = _resolve_choices(values.get(pname))
        if choices:
            parser.add_argument(pname, nargs="?", type=str.lower, choices=choices)
        else:
            parser.add_argument(pname, nargs="?")
    return parser


def _resolve_from_ns(fn, ns) -> tuple | None:
    """Return (pname, choice_val, plugin_cls, raw_fn) if a resolver matches the parsed namespace."""
    resolvers = getattr(fn, _COMMAND_RESOLVERS_ATTR, {})
    for pname, (resolver_fn, method_name) in resolvers.items():
        choice_val = getattr(ns, pname, None)
        if choice_val is None:
            continue
        try:
            plugin_cls = resolver_fn(choice_val)
        except Exception:
            continue
        static = inspect.getattr_static(plugin_cls, method_name, None)
        if static is None:
            continue
        raw_fn = static.__func__ if isinstance(static, classmethod) else static
        if not _is_command(raw_fn):
            continue
        return pname, choice_val, plugin_cls, raw_fn
    return None


class _RichHelpAction(_argparse.Action):
    def __init__(self, option_strings, dest=SUPPRESS, default=SUPPRESS, help=None):
        super().__init__(option_strings=option_strings, dest=dest, default=default, nargs=0, help=help)

    def __call__(self, parser, _namespace, _values, _option_string=None):
        _rich_help(parser)
        parser.exit()


def _rich_help(parser: ArgumentParser) -> None:
    # Build usage directly from parser.usage template to avoid locale issues with format_usage()
    usage_body = (parser.usage or "%(prog)s [options]") % {"prog": parser.prog}
    usage_line = Text()
    usage_line.append("usage: ", style="cli.section")
    usage_line.append(parser.prog, style="cli.prog")
    rest = usage_body[len(parser.prog):]
    if rest:
        usage_line.append(rest, style="dim")
    console.print(usage_line)

    if parser.description:
        console.print()
        console.print(_Blockquote(Markdown(parser.description)))

    for group in parser._action_groups:
        visible = [
            a for a in group._group_actions
            if isinstance(a, _argparse._SubParsersAction) or a.help != SUPPRESS
        ]
        if not visible:
            continue
        console.print()
        console.print(Text(group.title + ":", style="cli.section"))
        _render_actions(visible)


_HELP_COL = 30


def _render_lhs_help(lhs: Text, help_text: str) -> None:
    if len(lhs.plain) >= _HELP_COL:
        console.print(lhs)
        if help_text:
            console.print(Text(" " * _HELP_COL + help_text))
    else:
        lhs.append(" " * (_HELP_COL - len(lhs.plain)))
        lhs.append(help_text)
        console.print(lhs)


def _render_actions(actions) -> None:
    for action in actions:
        if isinstance(action, _argparse._SubParsersAction):
            for choice in action._choices_actions:
                lhs = Text("  ")
                lhs.append(choice.metavar or choice.dest, style="cli.flag.long")
                _render_lhs_help(lhs, choice.help or "")
            continue

        lhs = Text("  ")
        if action.option_strings:
            for i, flag in enumerate(action.option_strings):
                if i:
                    lhs.append(", ", style="cli.metavar")
                style = "cli.flag.short" if not flag.startswith("--") else "cli.flag.long"
                lhs.append(flag, style=style)
            if action.metavar:
                lhs.append(f" {action.metavar}", style="cli.metavar")
        else:
            meta = action.metavar or action.dest
            name, _, choices = meta.partition(" ")
            lhs.append(name, style="cli.positional")
            if choices:
                lhs.append(f" {choices}", style="cli.metavar")
        _render_lhs_help(lhs, action.help or "")


def _make_parser(prog: str, desc: str) -> ArgumentParser:
    parser = ArgumentParser(prog=prog, description=desc, add_help=False, formatter_class=RawDescriptionHelpFormatter)
    parser.add_argument("-h", "--help", action=_RichHelpAction, default=SUPPRESS, help="show this help message and exit")
    return parser


def _run_command(cls, prog: str, desc: str, method_name: str, commands: dict, argv: list[str]) -> None:
    fn, is_classmethod = commands[method_name]
    cmd_desc = getattr(fn, _COMMAND_DESC_ATTR, None) or inspect.getdoc(fn) or desc

    # Phase 1: parse positionals only to discover which resolver applies
    pos_ns, _ = _build_positionals_parser(fn).parse_known_args(argv)
    resolver = _resolve_from_ns(fn, pos_ns)

    # Phase 2: build full parser with resolved context
    parser = _make_parser(prog, cmd_desc)
    extra_kwargs = {}
    parse_argv = argv
    if resolver:
        pname, choice_val, plugin_cls, raw_fn = resolver
        parser.prog = f"{prog} {choice_val}"
        parser.description = getattr(raw_fn, _COMMAND_DESC_ATTR, None) or inspect.getdoc(raw_fn) or cmd_desc
        _fill_merged_parser(parser, fn, raw_fn, plugin_cls, pname)
        idx = next((i for i, a in enumerate(argv) if a.lower() == choice_val), None)
        parse_argv = argv[:idx] + argv[idx + 1:] if idx is not None else argv
        extra_kwargs = {pname: choice_val}
    else:
        _build_params(parser, fn)

    _apply_compact_usage(parser)
    namespace = parser.parse_args(parse_argv)

    try:
        target = getattr(cls, method_name) if is_classmethod else getattr(cls(), method_name)
        target(**{**vars(namespace), **extra_kwargs})
    except Exception as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        sys.exit(1)


def _run(cls, argv: list[str] | None) -> None:
    argv = argv if argv is not None else sys.argv[1:]
    prog = getattr(cls, _CLI_NAME_ATTR, cls.__name__.lower())
    desc = getattr(cls, _CLI_DESC_ATTR, "")
    commands = _collect_commands(cls)

    # Phase 1a: for multi-command tools, identify which command to run
    if len(commands) > 1:
        cmd_parser = ArgumentParser(add_help=False)
        cmd_parser.add_argument("subcommand", nargs="?",
                                choices=[_snake_to_kebab(k) for k in commands])
        cmd_ns, _ = cmd_parser.parse_known_args(
            [a for a in argv if a not in ("-h", "--help")]
        )
        if cmd_ns.subcommand is None:
            _show_commands_help(prog, desc, commands)
            return
        method_name = next(k for k in commands if _snake_to_kebab(k) == cmd_ns.subcommand)
        idx = argv.index(cmd_ns.subcommand)
        argv = argv[:idx] + argv[idx + 1:]
        prog = f"{prog} {cmd_ns.subcommand}"
    else:
        method_name = next(iter(commands))

    # Phase 1b + 2: resolver detection and full parser — same path for all tools
    _run_command(cls, prog, desc, method_name, commands, argv)


def _show_commands_help(prog: str, desc: str, commands: dict) -> None:
    parser = _make_parser(prog, desc)
    parser.usage = "%(prog)s <command> [options]"
    subs = parser.add_subparsers(title="commands", metavar="COMMAND")
    for method_name, (fn, _) in commands.items():
        cmd_doc = getattr(fn, _COMMAND_DESC_ATTR, None) or inspect.getdoc(fn) or ""
        subs.add_parser(_snake_to_kebab(method_name), help=cmd_doc)
    _rich_help(parser)
