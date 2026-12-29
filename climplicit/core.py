from __future__ import annotations

import argparse as _argparse
import inspect
import sys
from argparse import ArgumentParser, SUPPRESS
from typing import Any, get_args, get_origin, get_type_hints

from rich.console import Console
from rich.markdown import Markdown
from rich.segment import Segment
from rich.text import Text
from rich.theme import Theme


class _Blockquote:
    """Renders a renderable with a dim '│ ' prefix on every line."""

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
_COMMAND_METAVARS_ATTR = "_climplicit_metavars"
_COMMAND_RESOLVERS_ATTR = "_climplicit_resolvers"
_COMMAND_IGNORES_ATTR = "_climplicit_ignores"
_COMMAND_DESC_ATTR = "_climplicit_cmd_desc"
_COMMAND_HIDE_ATTR = "_climplicit_hide"
_COMMAND_CHECKS_ATTR = "_climplicit_checks"
_COMMAND_LONGS_ATTR = "_climplicit_longs"
_COMMAND_VERBATIM_ATTR = "_climplicit_verbatim"
_CLI_NAME_ATTR = "_climplicit_name"
_CLI_DESC_ATTR = "_climplicit_desc"

_HELP_FLAGS = ("-h", "--help")

# Every @tool class: {tool name: {"cls", "desc", "entry_point"}}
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
    metavars: dict[str, str] | None = None,
    checks: list | None = None,
    longs: dict[str, str] | None = None,
    verbatim: bool = False,
):
    """Mark a method as a CLI subcommand.

    desc       — help text for this command (default: the method's docstring)
    descs      — per-parameter help strings keyed by parameter name
    values     — per-parameter type or choices: a list, a type, or a callable() -> list
    pseudos    — per-parameter name overrides (affects flag name and metavar)
    validators — per-parameter validator callables: fn(value) returns
                 (bool, error_str) or raises ValueError
    shorts     — per-parameter single-character shorthand flags (e.g. {"output": "o"})
    longs      — long names for one-letter parameters, which only get a short
                 flag otherwise (e.g. {"t": "strength"} gives -t, --strength)
    resolvers  — {param: (resolver_fn, method_name)}: resolver_fn(choice) returns a
                 class whose ``method_name`` command adds options for that choice
    ignores    — used on a resolved command: parameters for which the base
                 command's definition wins
    hides      — parameters to leave out of the help (they are still parsed)
    metavars   — per-parameter metavar text in the help; does not affect parsing
    checks     — rules over several values: each callable is passed the parsed
                 values of the parameters its own signature names, and returns
                 (bool, error_str) or raises ValueError
    verbatim   — for commands with *args: once the arguments before *args are
                 given, everything that follows is forwarded untouched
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
        setattr(f, _COMMAND_METAVARS_ATTR, metavars or {})
        setattr(f, _COMMAND_CHECKS_ATTR, checks or [])
        setattr(f, _COMMAND_LONGS_ATTR, longs or {})
        setattr(f, _COMMAND_VERBATIM_ATTR, verbatim)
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


def _parse_bool(val: str) -> bool:
    lowered = val.lower()
    if lowered in ("true", "yes", "1"):
        return True
    if lowered in ("false", "no", "0"):
        return False
    raise _argparse.ArgumentTypeError("choose from: true, false, yes, no, 1, 0")


_parse_bool.__name__ = "bool"


def _unwrap_optional(hint):
    """Return X for ``X | None``; any other hint is returned unchanged."""
    args = get_args(hint)
    if type(None) in args:
        return next(a for a in args if a is not type(None))
    return hint


def _is_list(hint) -> bool:
    return hint is list or get_origin(hint) is list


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
    metavars: dict[str, str] | None = None,
    longs: dict[str, str] | None = None,
) -> None:
    """Add a single function parameter to *parser* as an argparse argument.

    Required parameters (no default) become positionals; ``bool`` defaults
    become ``store_true``/``store_false`` flags; everything else becomes a
    typed ``--flag``.  A one-letter name gives ``-x`` instead.  ``list[X]``
    takes one or more values, each converted to ``X``.  Parameters listed in *hides* are added with
    ``help=SUPPRESS`` so they still receive their default value but are
    invisible in ``--help`` output.
    """
    from argparse import ArgumentTypeError

    hidden = name in (hides or set())
    hint = hints.get(name)
    default = None if param.default is inspect.Parameter.empty else param.default
    required = param.default is inspect.Parameter.empty

    if type(None) in get_args(hint):
        hint = _unwrap_optional(hint)
        required = False

    if hint is None:
        hint = _infer_type(default)

    # For a list, everything below applies to the individual items.
    is_list = _is_list(hint)
    if is_list:
        hint = next(iter(get_args(hint)), str)

    spec = (values or {}).get(name)
    choices = None
    if spec is not None:
        hint, choices = _resolve_value_spec(spec)

    if hint is bool and (required or is_list):
        hint = _parse_bool

    validator = (validators or {}).get(name)
    if validator is not None:
        inner = hint

        def _validated(val, _inner=inner, _v=validator):
            converted = _inner(val) if _inner is not str else val
            try:
                result = _v(converted)
            except ValueError as e:
                raise ArgumentTypeError(str(e)) from e
            ok, err = (True, None) if result is None else result
            if not ok:
                raise ArgumentTypeError(err)
            return converted

        _validated.__name__ = getattr(inner, "__name__", "value")
        hint = _validated

    pseudo = (pseudos or {}).get(name, name)
    kebab = _snake_to_kebab(pseudo)
    short = (shorts or {}).get(name)
    long = (longs or {}).get(name)
    if len(kebab) == 1:
        flags = [f"-{short or kebab}"]
    else:
        flags = ([f"-{short}"] if short else []) + [f"--{kebab}"]
    if long:
        flags.append(f"--{_snake_to_kebab(long)}")
    if not required and (taken := sorted(set(flags) & set(_HELP_FLAGS))):
        raise TypeError(
            f"parameter {name!r} would get {taken[0]}, which is taken by the help flag; "
            "rename it, or give it another flag with shorts or pseudos"
        )
    custom_help = (descs or {}).get(name, "")
    metavar_override = (metavars or {}).get(name)

    if required:
        meta = metavar_override or (f"{kebab} {' | '.join(choices)}" if choices else kebab)
        parser.add_argument(
            name,
            type=hint,
            nargs="+" if is_list else None,
            metavar=meta,
            choices=choices,
            help=SUPPRESS if hidden else custom_help or None,
        )
    elif hint is bool:
        parser.add_argument(
            *flags,
            action="store_false" if default else "store_true",
            dest=name,
            default=bool(default),
            help=SUPPRESS if hidden else custom_help or None,
        )
    else:
        meta = metavar_override or (
            " | ".join(choices)
            if choices
            else getattr(hint, "__name__", str(hint)).upper()
        )
        default_hint = f"[{default!r}]"
        help_text = f"{custom_help}  {default_hint}" if custom_help else default_hint
        parser.add_argument(
            *flags,
            type=hint,
            nargs="+" if is_list else None,
            default=default,
            metavar=meta,
            dest=name,
            help=SUPPRESS if hidden else help_text,
            choices=choices,
        )


def _apply_compact_usage(parser: ArgumentParser) -> None:
    """Set a compact usage string: ``prog positionals [options] [-- ...]``.

    A verbatim command reads ``prog [options] positionals [args...]``, as
    options of its own have to come first.
    """
    positionals = []
    for a in parser._actions:
        if a.option_strings or a.help == SUPPRESS:
            continue
        name = _snake_to_kebab(a.dest)
        positionals.append(f"{name}..." if a.nargs == "+" else name)
    pos_str = (" " + " ".join(positionals)) if positionals else ""
    if getattr(parser, "verbatim", False):
        parser.usage = f"%(prog)s [options]{pos_str} [args...]"
        return
    remainder_str = " [-- ...]" if hasattr(parser, "forwards") else ""
    parser.usage = f"%(prog)s{pos_str} [options]{remainder_str}"


def _var_positional(fn) -> str | None:
    """Return the name of *fn*'s ``*args`` parameter, if it has one."""
    return next(
        (
            p.name
            for p in inspect.signature(fn).parameters.values()
            if p.kind == inspect.Parameter.VAR_POSITIONAL
        ),
        None,
    )


def _set_forwards(parser: ArgumentParser, fn, name: str) -> None:
    """Describe *fn*'s ``*args`` for usage and help.

    It is not an argparse argument: it is filled from the unparsed leftovers,
    which keeps them in order.
    """
    descs = getattr(fn, _COMMAND_DESCS_ATTR, {})
    hides = getattr(fn, _COMMAND_HIDE_ATTR, set())
    parser.forwards = _argparse.Namespace(
        option_strings=[],
        metavar=None,
        dest=name,
        help=SUPPRESS if name in hides else (descs.get(name) or "additional arguments forwarded verbatim"),
    )


def _build_params(parser: ArgumentParser, fn) -> None:
    """Add all parameters of *fn* to *parser*, reading decorator metadata from *fn*."""
    hints = get_type_hints(fn)
    descs = getattr(fn, _COMMAND_DESCS_ATTR, {})
    values = getattr(fn, _COMMAND_VALUES_ATTR, {})
    pseudos = getattr(fn, _COMMAND_PSEUDOS_ATTR, {})
    validators = getattr(fn, _COMMAND_VALIDATORS_ATTR, {})
    shorts = getattr(fn, _COMMAND_SHORTS_ATTR, {})
    hides = getattr(fn, _COMMAND_HIDE_ATTR, set())
    metavars = getattr(fn, _COMMAND_METAVARS_ATTR, {})
    longs = getattr(fn, _COMMAND_LONGS_ATTR, {})
    for pname, param in inspect.signature(fn).parameters.items():
        if pname in ("self", "cls"):
            continue
        if param.kind == inspect.Parameter.VAR_KEYWORD:
            continue
        if param.kind == inspect.Parameter.VAR_POSITIONAL:
            _set_forwards(parser, fn, pname)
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
            metavars,
            longs,
        )


def _fill_merged_parser(
    parser: ArgumentParser, base_fn, plugin_fn, plugin_cls, choice_pname: str
) -> None:
    """Add base params + plugin params to parser, applying exclude/ignore/override rules.

    *choice_pname*, the parameter that selected the plugin, always stays the
    base command's. As a positional it is left out of the help, which already
    names the choice.
    """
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
    metavars_b = getattr(base_fn, _COMMAND_METAVARS_ATTR, {})
    longs_b = getattr(base_fn, _COMMAND_LONGS_ATTR, {})

    for bpname, bparam in inspect.signature(base_fn).parameters.items():
        if bpname in ("self", "cls"):
            continue
        if bparam.kind in (
            inspect.Parameter.VAR_POSITIONAL,
            inspect.Parameter.VAR_KEYWORD,
        ):
            continue
        hidden = hides_b | hides_p
        if bpname == choice_pname:
            if bparam.default is inspect.Parameter.empty:
                hidden = hidden | {bpname}
        elif bpname in excludes or (bpname in plugin_params and bpname not in ignores):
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
            hidden,
            metavars_b,
            longs_b,
        )

    hints_p = get_type_hints(plugin_fn)
    descs_p = getattr(plugin_fn, _COMMAND_DESCS_ATTR, {})
    values_p = getattr(plugin_fn, _COMMAND_VALUES_ATTR, {})
    pseudos_p = getattr(plugin_fn, _COMMAND_PSEUDOS_ATTR, {})
    validators_p = getattr(plugin_fn, _COMMAND_VALIDATORS_ATTR, {})
    shorts_p = getattr(plugin_fn, _COMMAND_SHORTS_ATTR, {})
    metavars_p = getattr(plugin_fn, _COMMAND_METAVARS_ATTR, {})
    longs_p = getattr(plugin_fn, _COMMAND_LONGS_ATTR, {})

    var_pos = _var_positional(base_fn)
    if var_pos:
        _set_forwards(parser, base_fn, var_pos)

    extra = parser.add_argument_group("extra options")
    for ppname, ppparam in inspect.signature(plugin_fn).parameters.items():
        if ppname in ("self", "cls"):
            continue
        if ppparam.kind == inspect.Parameter.VAR_KEYWORD:
            continue
        if ppparam.kind == inspect.Parameter.VAR_POSITIONAL:
            if not hasattr(parser, "forwards"):
                _set_forwards(parser, plugin_fn, ppname)
            continue
        if ppname in ignores or ppname == choice_pname:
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
            metavars_p,
            longs_p,
        )


def _resolve_choices(spec) -> list | None:
    """Return lowercase choices list from a values spec entry, or None."""
    if spec is None:
        return None
    return _resolve_value_spec(spec)[1]


class _Unparsed(Exception):
    pass


class _LenientParser(ArgumentParser):
    """Parser for looking ahead: raises instead of reporting errors and exiting."""

    def error(self, message):
        raise _Unparsed(message)


def _parse_lenient(fn, argv: list[str]) -> tuple | None:
    """Parse *argv* against *fn*'s parameters without converting or validating.

    Knowing which options take a value is what keeps those values from being
    read as positionals. Returns ``(namespace, unknown)``, or None if *argv*
    cannot be split.
    """
    parser = _LenientParser(add_help=False, allow_abbrev=False)
    _build_params(parser, fn)
    for action in parser._actions:
        action.type = action.choices = None
        action.required = False
        if action.nargs == "+":
            action.nargs = "*"
        elif not action.option_strings or action.nargs is None:
            action.nargs = "?"  # a missing value is for the real parser to report
    try:
        return parser.parse_known_intermixed_args(argv)
    except _Unparsed:
        return None


def _resolve(fn, argv: list[str]) -> tuple | None:
    """Return (pname, choice_val, plugin_cls, raw_fn) if *argv* selects a resolver."""
    resolvers = getattr(fn, _COMMAND_RESOLVERS_ATTR, {})
    parsed = _parse_lenient(fn, argv) if resolvers else None
    if parsed is None:
        return None
    values = getattr(fn, _COMMAND_VALUES_ATTR, {})
    for pname, (resolver_fn, method_name) in resolvers.items():
        choice_val = getattr(parsed[0], pname, None)
        if choice_val is None:
            continue
        if pname in values and isinstance(choice_val, str):
            choice_val = choice_val.lower()
            _, choices = _resolve_value_spec(values[pname])
            if choices is not None and choice_val not in choices:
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


def _split_verbatim(fn, argv: list[str]) -> tuple[list[str], list[str]]:
    """Split *argv* into the command's own part and the part to forward as is.

    The split follows the argument that fills the last positional before
    ``*args``. Without such positionals it precedes the first argument that is
    no declared option.
    """
    required = [
        name
        for name, param in inspect.signature(fn).parameters.items()
        if name not in ("self", "cls")
        and param.default is inspect.Parameter.empty
        and param.kind == inspect.Parameter.POSITIONAL_OR_KEYWORD
    ]
    for i in range(len(argv) + 1):
        parsed = _parse_lenient(fn, argv[:i])
        if parsed is None:
            continue
        if required:
            if all(getattr(parsed[0], name, None) not in (None, []) for name in required):
                return argv[:i], argv[i:]
        elif i < len(argv):
            if argv[i] == "--":
                return argv[:i], argv[i + 1 :]
            following = _parse_lenient(fn, argv[: i + 1])
            if following and len(following[1]) > len(parsed[1]) and argv[i] not in _HELP_FLAGS:
                return argv[:i], argv[i:]
    return argv, []


def _parse_forwarding(parser: ArgumentParser, argv: list[str]) -> tuple:
    """Parse the declared options and return (namespace, arguments to forward).

    Declared options are recognised anywhere before "--". Anything unknown,
    and everything after "--", is forwarded.
    """
    end = argv.index("--") if "--" in argv else len(argv)
    namespace, unknown = parser.parse_known_args(argv[:end])
    return namespace, unknown + argv[end + 1 :]


def _run_checks(parser: ArgumentParser, fns: list, values: dict) -> None:
    """Run the ``checks`` of *fns* and report the first failure as a usage error."""
    declared = {name for fn in fns for name in inspect.signature(fn).parameters}
    for fn in fns:
        for check in getattr(fn, _COMMAND_CHECKS_ATTR, []):
            names = list(inspect.signature(check).parameters)
            if unknown := [n for n in names if n not in declared and n not in values]:
                raise TypeError(f"check names unknown parameter(s): {', '.join(unknown)}")
            # a parameter that the resolved class excluded has no value to check
            if any(n not in values for n in names):
                continue
            try:
                result = check(**{n: values[n] for n in names})
            except ValueError as e:
                parser.error(str(e))
            ok, message = (True, None) if result is None else result
            if not ok:
                parser.error(message)


def _require_after_choice(
    parser: ArgumentParser, argv: list[str], fn, plugin_fn, pname: str, choice_val
) -> None:
    """Reject options of the resolved class that stand before the choice."""
    for i in range(len(argv)):
        parsed = _parse_lenient(fn, argv[: i + 1])
        if parsed and str(getattr(parsed[0], pname, None)).lower() == str(choice_val).lower():
            break
    else:
        return
    # options the command declares itself may stand anywhere
    own = set(inspect.signature(fn).parameters) - getattr(plugin_fn, _COMMAND_IGNORES_ATTR, set())
    for token in argv[:i]:
        if not token.startswith("-") or token == "--":
            continue
        flag = token.split("=", 1)[0]
        action = parser._option_string_actions.get(flag if flag.startswith("--") else flag[:2])
        if action and action.dest not in own:
            parser.error(f"{flag} is an option of {choice_val} and must come after it")


def _reject_options_before_choice(parser: ArgumentParser, argv: list[str], fn) -> None:
    """Explain the likely mistake when no choice could be made out of *argv*.

    An unknown option taking a value shifts that value into the choice's place,
    which would otherwise be reported as an invalid choice.
    """
    resolvers = getattr(fn, _COMMAND_RESOLVERS_ATTR, {})
    parsed = _parse_lenient(fn, argv) if resolvers else None
    if parsed is None or any(a in _HELP_FLAGS for a in argv):
        return
    pname = next(iter(resolvers))
    unknown = [a for a in parsed[1] if a.startswith("-")]
    choice = getattr(parsed[0], pname, None)
    values = getattr(fn, _COMMAND_VALUES_ATTR, {})
    choices = _resolve_choices(values.get(pname))
    if unknown and choices and str(choice).lower() not in choices:
        flag = unknown[0].split("=", 1)[0]
        parser.error(
            f"unrecognized argument {flag}; options of a {_snake_to_kebab(pname)} must come after it"
        )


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
        actions = list(group._group_actions)
        if group is parser._positionals and hasattr(parser, "forwards"):
            actions.append(parser.forwards)
        visible = [
            a
            for a in actions
            if isinstance(a, _argparse._SubParsersAction) or a.help != SUPPRESS
        ]
        if not visible:
            continue
        console.print()
        console.print(Text(group.title + ":", style="cli.section"))
        _render_actions(visible)


_HELP_COL = 30


def _render_lhs_help(lhs: Text, help_text: str) -> None:
    """Print *lhs*, then *help_text* wrapped within its own column.

    The help starts on the next line if *lhs* reaches into that column.
    """
    lines = list(Text(help_text).wrap(console, max(console.width - _HELP_COL, 20)))
    if len(lhs.plain) >= _HELP_COL:
        console.print(lhs)
    else:
        lhs.append(" " * (_HELP_COL - len(lhs.plain)))
        if lines:
            lhs.append_text(lines.pop(0))
        console.print(lhs)
    for line in lines:
        console.print(Text(" " * _HELP_COL) + line)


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
    """Create an ArgumentParser whose ``--help`` is rendered with Rich."""
    parser = ArgumentParser(prog=prog, description=desc, add_help=False, allow_abbrev=False)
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

    Phase 1 — look ahead for which resolver (if any) applies.
    Phase 2 — build the full parser (merged base+plugin or plain), parse, and call.
    """
    fn, is_classmethod = commands[method_name]
    cmd_desc = getattr(fn, _COMMAND_DESC_ATTR, None) or inspect.getdoc(fn) or desc

    resolver = _resolve(fn, argv)

    parser = _make_parser(prog, cmd_desc)
    var_pos = _var_positional(fn)
    forward_name = var_pos
    checked = [fn]
    if resolver:
        pname, choice_val, plugin_cls, raw_fn = resolver
        parser.prog = f"{prog} {choice_val}"
        parser.description = (
            getattr(raw_fn, _COMMAND_DESC_ATTR, None)
            or inspect.getdoc(raw_fn)
            or cmd_desc
        )
        _fill_merged_parser(parser, fn, raw_fn, plugin_cls, pname)
        forward_name = var_pos or _var_positional(raw_fn)
        checked.append(raw_fn)
    else:
        _build_params(parser, fn)

    parser.verbatim = bool(forward_name) and getattr(fn, _COMMAND_VERBATIM_ATTR, False)
    _apply_compact_usage(parser)
    own, rest = _split_verbatim(fn, argv) if parser.verbatim else (argv, [])
    if resolver:
        _require_after_choice(parser, own, fn, raw_fn, pname, choice_val)
    elif not var_pos:
        _reject_options_before_choice(parser, own, fn)

    if parser.verbatim:
        namespace = parser.parse_args(own)
        setattr(namespace, forward_name, rest)
    elif forward_name:
        namespace, forwarded = _parse_forwarding(parser, argv)
        setattr(namespace, forward_name, forwarded)
    else:
        namespace = parser.parse_args(argv)

    _run_checks(parser, checked, vars(namespace))

    try:
        target = (
            getattr(cls, method_name) if is_classmethod else getattr(cls(), method_name)
        )
        ns_dict = dict(vars(namespace))
        args = []
        if var_pos:
            # Everything declared before *args has to be passed positionally.
            for name, param in inspect.signature(fn).parameters.items():
                if name == var_pos:
                    break
                if name not in ("self", "cls"):
                    args.append(ns_dict.pop(name, param.default))
            args += ns_dict.pop(var_pos)
        target(*args, **ns_dict)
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
        cmd_parser = ArgumentParser(add_help=False, allow_abbrev=False)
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
