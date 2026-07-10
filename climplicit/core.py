from __future__ import annotations

import argparse as _argparse
import inspect
import sys
from argparse import ArgumentParser, REMAINDER, SUPPRESS
from typing import Any, get_type_hints

from rich.console import Console
from rich.markdown import Markdown
from rich.segment import Segment
from rich.text import Text
from rich.theme import Theme


class _Blockquote:
    """Renders a renderable with a dim '│ ' prefix on every line — no Panel overhead."""

    def __init__(self, renderable):
        self._renderable = renderable

    def __rich_console__(self, console, options):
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


console = Console(
    theme=Theme(
        {
            "cli.flag.short": "cyan",
            "cli.flag.long": "bold cyan",
            "cli.metavar": "dim",
            "cli.positional": "bold cyan",
            "cli.section": "bold",
            "cli.prog": "bold cyan",
        }
    )
)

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
    """Register a class as a named CLI tool.

    Attaches a ``main(argv=None)`` classmethod that parses argv and dispatches
    to the appropriate ``@command`` method.  Also populates ``REGISTRY`` so
    external tooling (``climplicit-generate``) can discover all tools in a
    package without importing them individually.

    The description shown in ``--help`` is resolved in priority order:
    ``desc`` kwarg → class docstring → empty string.
    """

    def decorator(cls):
        resolved_desc = (
            (inspect.cleandoc(desc) if desc else None) or inspect.getdoc(cls) or ""
        )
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
) -> None:
    """Add a single function parameter to *parser* as an argparse argument.

    Required parameters (no default) become positionals; ``bool`` defaults
    become ``store_true``/``store_false`` flags; everything else becomes a
    typed ``--flag``.  Parameters listed in *hides* are added with
    ``help=SUPPRESS`` so they still receive their default value but are
    invisible in ``--help`` output.
    """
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
        parser.add_argument(
            name,
            type=hint,
            metavar=meta,
            choices=choices,
            help=SUPPRESS if hidden else custom_help or None,
        )
    elif hint is bool:
        flags = [f"-{short}", flag] if short else [flag]
        parser.add_argument(
            *flags,
            action="store_false" if default else "store_true",
            dest=name,
            default=bool(default),
            help=SUPPRESS if hidden else custom_help or None,
        )
    else:
        flags = [f"-{short}", flag] if short else [flag]
        meta = (
            " | ".join(choices)
            if choices
            else getattr(hint, "__name__", str(hint)).upper()
        )
        default_hint = f"[{default!r}]"
        help_text = f"{custom_help}  {default_hint}" if custom_help else default_hint
        parser.add_argument(
            *flags,
            type=hint,
            default=default,
            metavar=meta,
            dest=name,
            help=SUPPRESS if hidden else help_text,
            choices=choices,
        )


def _apply_compact_usage(parser: ArgumentParser) -> None:
    """Set a compact usage string: ``prog positionals [options] [-- ...]``."""
    positionals = []
    has_remainder = False
    for a in parser._actions:
        if a.option_strings:
            continue
        if a.nargs == REMAINDER:
            has_remainder = True
        else:
            positionals.append(_snake_to_kebab(a.dest))
    pos_str = (" " + " ".join(positionals)) if positionals else ""
    remainder_str = " [-- ...]" if has_remainder else ""
    parser.usage = f"%(prog)s{pos_str} [options]{remainder_str}"


def _build_params(parser: ArgumentParser, fn) -> None:
    """Add all parameters of *fn* to *parser*, reading decorator metadata from *fn*."""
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
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            continue
        if param.kind == inspect.Parameter.VAR_POSITIONAL:
            parser.add_argument(
                pname,
                nargs=REMAINDER,
                help=SUPPRESS if pname in hides else (descs.get(pname) or "additional arguments forwarded verbatim"),
            )
            continue
        _add_param(
            parser,
            pname,
            param,
            hints,
            descs,
            values,
            pseudos,
            validators,
            shorts,
            hides,
        )


def _fill_merged_parser(
    parser: ArgumentParser, base_fn, plugin_fn, plugin_cls, skip_pname: str
) -> None:
    """Add base params + plugin params to parser, applying exclude/ignore/override rules."""
    excludes = set(getattr(plugin_cls, "cli_excludes", []))
    ignores = getattr(plugin_fn, _COMMAND_IGNORES_ATTR, set())
    plugin_params = {
        pn
        for pn, pp in inspect.signature(plugin_fn).parameters.items()
        if pn not in ("self", "cls")
        and pp.kind
        not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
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
        if bparam.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            continue
        if bpname == skip_pname or bpname in excludes:
            continue
        if bpname in plugin_params and bpname not in ignores:
            continue
        _add_param(
            parser,
            bpname,
            bparam,
            hints_b,
            descs_b,
            values_b,
            pseudos_b,
            validators_b,
            shorts_b,
            hides_b | hides_p,
        )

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
        if ppparam.kind == inspect.Parameter.VAR_KEYWORD:
            continue
        if ppparam.kind == inspect.Parameter.VAR_POSITIONAL:
            extra.add_argument(
                ppname,
                nargs=REMAINDER,
                help=SUPPRESS if ppname in hides_p else (descs_p.get(ppname) or "additional arguments forwarded verbatim"),
            )
            continue
        if ppname in ignores:
            continue
        _add_param(
            extra,
            ppname,
            ppparam,
            hints_p,
            descs_p,
            values_p,
            pseudos_p,
            validators_p,
            shorts_p,
            hides_p,
        )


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
        if param.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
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
    """Argparse action that renders Rich-formatted help instead of the default formatter."""

    def __init__(self, option_strings, dest=SUPPRESS, default=SUPPRESS, help=None):
        super().__init__(
            option_strings=option_strings,
            dest=dest,
            default=default,
            nargs=0,
            help=help,
        )

    def __call__(self, parser, _namespace, _values, _option_string=None):
        _rich_help(parser)
        parser.exit()


def _rich_help(parser: ArgumentParser) -> None:
    """Print Rich-formatted help for *parser* to the console."""
    usage_body = (parser.usage or "%(prog)s [options]") % {"prog": parser.prog}
    usage_line = Text()
    usage_line.append("usage: ", style="cli.section")
    usage_line.append(parser.prog, style="cli.prog")
    rest = usage_body[len(parser.prog) :]
    if rest:
        usage_line.append(rest, style="dim")
    console.print(usage_line)

    if parser.description:
        console.print()
        console.print(_Blockquote(Markdown(parser.description)))

    for group in parser._action_groups:
        visible = [
            a
            for a in group._group_actions
            if isinstance(a, _argparse._SubParsersAction) or a.help != SUPPRESS
        ]
        if not visible:
            continue
        console.print()
        console.print(Text(group.title + ":", style="cli.section"))
        _render_actions(visible)


_HELP_COL = 30


def _render_lhs_help(lhs: Text, help_text: str) -> None:
    """Print *lhs* padded to ``_HELP_COL``, then *help_text*; wraps to next line if lhs is too wide."""
    if len(lhs.plain) >= _HELP_COL:
        console.print(lhs)
        if help_text:
            console.print(Text(" " * _HELP_COL + help_text))
    else:
        lhs.append(" " * (_HELP_COL - len(lhs.plain)))
        lhs.append(help_text)
        console.print(lhs)


def _render_actions(actions) -> None:
    """Render a list of argparse actions as styled Rich text rows."""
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
                style = (
                    "cli.flag.short" if not flag.startswith("--") else "cli.flag.long"
                )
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
    """Create a base ArgumentParser with ``add_help=False`` and our Rich help action wired in."""
    parser = ArgumentParser(prog=prog, description=desc, add_help=False)
    parser.add_argument(
        "-h",
        "--help",
        action=_RichHelpAction,
        default=SUPPRESS,
        help="show this help message and exit",
    )
    return parser


def _run_command(
    cls, prog: str, desc: str, method_name: str, commands: dict, argv: list[str]
) -> None:
    """Two-phase parse and dispatch for a single command.

    Phase 1 — parse positionals only to detect which resolver (if any) applies.
    Phase 2 — build the full parser (merged base+plugin or plain), parse, and call.
    """
    fn, is_classmethod = commands[method_name]
    cmd_desc = getattr(fn, _COMMAND_DESC_ATTR, None) or inspect.getdoc(fn) or desc

    pos_ns, _ = _build_positionals_parser(fn).parse_known_args(argv)
    resolver = _resolve_from_ns(fn, pos_ns)

    parser = _make_parser(prog, cmd_desc)
    extra_kwargs = {}
    parse_argv = argv
    if resolver:
        pname, choice_val, plugin_cls, raw_fn = resolver
        parser.prog = f"{prog} {choice_val}"
        parser.description = (
            getattr(raw_fn, _COMMAND_DESC_ATTR, None)
            or inspect.getdoc(raw_fn)
            or cmd_desc
        )
        _fill_merged_parser(parser, fn, raw_fn, plugin_cls, pname)
        idx = next((i for i, a in enumerate(argv) if a.lower() == choice_val), None)
        parse_argv = argv[:idx] + argv[idx + 1 :] if idx is not None else argv
        extra_kwargs = {pname: choice_val}
    else:
        _build_params(parser, fn)

    _apply_compact_usage(parser)
    namespace = parser.parse_args(parse_argv)

    try:
        target = (
            getattr(cls, method_name) if is_classmethod else getattr(cls(), method_name)
        )
        ns_dict = {**vars(namespace), **extra_kwargs}
        var_pos = next(
            (n for n, p in inspect.signature(fn).parameters.items()
             if p.kind == inspect.Parameter.VAR_POSITIONAL),
            None,
        )
        if var_pos:
            pos_names = [
                n for n, p in inspect.signature(fn).parameters.items()
                if n not in ("self", "cls")
                and p.kind == inspect.Parameter.POSITIONAL_OR_KEYWORD
                and p.default is inspect.Parameter.empty
            ]
            pos_args = [ns_dict.pop(n) for n in pos_names if n in ns_dict]
            remainder = ns_dict.pop(var_pos, [])
            if remainder and remainder[0] == "--":
                remainder = remainder[1:]
            target(*pos_args, *remainder, **ns_dict)
        else:
            target(**ns_dict)
    except Exception as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        sys.exit(1)


def _show_commands_help(prog: str, desc: str, commands: dict) -> None:
    """Render top-level help listing all available subcommands."""
    parser = _make_parser(prog, desc)
    parser.usage = "%(prog)s <command> [options]"
    subs = parser.add_subparsers(title="commands", metavar="COMMAND")
    for method_name, (fn, _) in commands.items():
        cmd_doc = getattr(fn, _COMMAND_DESC_ATTR, None) or inspect.getdoc(fn) or ""
        subs.add_parser(_snake_to_kebab(method_name), help=cmd_doc)
    _rich_help(parser)


def _run(cls, argv: list[str] | None) -> None:
    """Entry point injected as ``cls.main``.  Routes to a command and dispatches."""
    argv = argv if argv is not None else sys.argv[1:]
    prog = getattr(cls, _CLI_NAME_ATTR, cls.__name__.lower())
    desc = getattr(cls, _CLI_DESC_ATTR, "")
    commands = _collect_commands(cls)

    if len(commands) > 1:
        cmd_parser = ArgumentParser(add_help=False)
        cmd_parser.add_argument(
            "subcommand", nargs="?", choices=[_snake_to_kebab(k) for k in commands]
        )
        cmd_ns, _ = cmd_parser.parse_known_args(
            [a for a in argv if a not in ("-h", "--help")]
        )
        if cmd_ns.subcommand is None:
            _show_commands_help(prog, desc, commands)
            return
        method_name = next(
            k for k in commands if _snake_to_kebab(k) == cmd_ns.subcommand
        )
        idx = argv.index(cmd_ns.subcommand)
        argv = argv[:idx] + argv[idx + 1 :]
        prog = f"{prog} {cmd_ns.subcommand}"
    else:
        method_name = next(iter(commands))

    _run_command(cls, prog, desc, method_name, commands, argv)
