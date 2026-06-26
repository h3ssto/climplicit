from __future__ import annotations

import inspect
import os
import sys
from argparse import ArgumentParser
from pathlib import Path
from typing import Any, get_type_hints

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

console = Console()

_COMMAND_ATTR = "_climplicit_command"
_COMMAND_DESCS_ATTR = "_climplicit_descs"
_COMMAND_VALUES_ATTR = "_climplicit_values"
_COMMAND_PSEUDOS_ATTR = "_climplicit_pseudos"
_COMMAND_VALIDATORS_ATTR = "_climplicit_validators"
_COMMAND_SHORTS_ATTR = "_climplicit_shorts"
_CLI_NAME_ATTR = "_climplicit_name"
_CLI_DESC_ATTR = "_climplicit_desc"

# { tool-name: { "cls", "desc", "entry_point" } }
REGISTRY: dict[str, dict[str, Any]] = {}


def command(
    fn=None,
    *,
    descs: dict[str, str] | None = None,
    values: dict[str, Any] | None = None,
    pseudos: dict[str, str] | None = None,
    validators: dict[str, Any] | None = None,
    shorts: dict[str, str] | None = None,
):
    """Mark a method as a CLI subcommand.

    descs      — per-parameter help strings keyed by parameter name
    values     — per-parameter type or choices: a list, a type, or a callable() -> list
    pseudos    — per-parameter CLI-friendly name overrides (affects flag name and metavar)
    validators — per-parameter validator callables: fn(value) -> (bool, error_str)
    shorts     — per-parameter single-character shorthand flags (e.g. {"output": "o"})
    """
    def decorator(f):
        setattr(f, _COMMAND_ATTR, True)
        setattr(f, _COMMAND_DESCS_ATTR, descs or {})
        setattr(f, _COMMAND_VALUES_ATTR, values or {})
        setattr(f, _COMMAND_PSEUDOS_ATTR, pseudos or {})
        setattr(f, _COMMAND_VALIDATORS_ATTR, validators or {})
        setattr(f, _COMMAND_SHORTS_ATTR, shorts or {})
        return f
    return decorator(fn) if fn is not None else decorator


def tool(name: str, *, desc: str | None = None):
    """Class decorator: registers the class as a named CLI tool and injects main()."""
    def decorator(cls):
        resolved_desc = desc or inspect.getdoc(cls) or ""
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
):
    from argparse import ArgumentTypeError

    hint = hints.get(name)
    default = None if param.default is inspect.Parameter.empty else param.default
    required = param.default is inspect.Parameter.empty

    args = getattr(hint, "__args__", None)
    if hint is not None and args and type(None) in args:
        hint = next(a for a in args if a is not type(None))
        required = False

    if hint is None:
        hint = _infer_type(default)

    # Apply values spec: overrides type and may add choices
    spec = (values or {}).get(name)
    choices = None
    if spec is not None:
        hint, choices = _resolve_value_spec(spec)

    # Wrap with validator if present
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
        parser.add_argument(name, type=hint, metavar=meta, choices=choices, help=custom_help or None)
    elif hint is bool:
        flags = [f"-{short}", flag] if short else [flag]
        parser.add_argument(*flags, action="store_false" if default else "store_true", dest=name, default=bool(default), help=custom_help or None)
    else:
        flags = [f"-{short}", flag] if short else [flag]
        meta = " | ".join(choices) if choices else getattr(hint, "__name__", str(hint)).upper()
        default_hint = f"[{default!r}]"
        help_text = f"{custom_help}  {default_hint}" if custom_help else default_hint
        parser.add_argument(*flags, type=hint, default=default, metavar=meta, dest=name, help=help_text, choices=choices)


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
    for pname, param in inspect.signature(fn).parameters.items():
        if pname in ("self", "cls"):
            continue
        if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
            continue
        _add_param(parser, pname, param, hints, descs, values, pseudos, validators, shorts)


def _build_subparser(subparsers, method_name: str, fn) -> ArgumentParser:
    doc = inspect.getdoc(fn) or ""
    sub = subparsers.add_parser(_snake_to_kebab(method_name), help=doc, description=doc)
    _build_params(sub, fn)
    _apply_compact_usage(sub)
    return sub


def _run(cls, argv: list[str] | None) -> None:
    argv = argv if argv is not None else sys.argv[1:]
    prog = getattr(cls, _CLI_NAME_ATTR, cls.__name__.lower())
    desc = getattr(cls, _CLI_DESC_ATTR, "")
    commands = _collect_commands(cls)

    if len(commands) == 1:
        _run_single(cls, prog, desc, commands, argv)
        return

    parser = ArgumentParser(prog=prog, description=desc, add_help=True)
    subparsers = parser.add_subparsers(dest="_subcommand", metavar="COMMAND")
    subparsers.required = True

    for method_name, (fn, _) in commands.items():
        _build_subparser(subparsers, method_name, fn)

    if not argv or set(argv) <= {"-h", "--help"}:
        _print_help(cls, prog, desc, commands)
        return

    try:
        namespace = parser.parse_args(argv)
    except SystemExit:
        if not (len(argv) >= 2 and argv[1] in ("-h", "--help")):
            _print_help(cls, prog, desc, commands)
        raise

    subcommand_key = next((k for k in commands if _snake_to_kebab(k) == namespace._subcommand), None)
    fn, is_classmethod = commands[subcommand_key]
    kwargs = {k: v for k, v in vars(namespace).items() if k != "_subcommand"}

    try:
        target = getattr(cls, subcommand_key) if is_classmethod else getattr(cls(), subcommand_key)
        target(**kwargs)
    except Exception as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        sys.exit(1)


def _run_single(cls, prog: str, desc: str, commands: dict, argv: list[str]) -> None:
    method_name, (fn, is_classmethod) = next(iter(commands.items()))
    parser = ArgumentParser(prog=prog, description=inspect.getdoc(fn) or desc, add_help=True)
    _build_params(parser, fn)
    _apply_compact_usage(parser)
    namespace = parser.parse_args(argv)

    try:
        target = getattr(cls, method_name) if is_classmethod else getattr(cls(), method_name)
        target(**vars(namespace))
    except Exception as exc:
        console.print(f"[bold red]Error:[/bold red] {exc}")
        sys.exit(1)


def _print_help(cls, prog: str, desc: str, commands: dict):
    body = Text()
    if desc:
        body.append(desc + "\n\n", style="dim")
    body.append("Usage: ", style="bold")
    body.append(f"{prog} ", style="cyan")
    body.append("<command> [options]\n\n", style="dim")
    body.append("Commands:\n", style="bold")
    for method_name, (fn, _) in commands.items():
        doc = inspect.getdoc(fn) or ""
        body.append(f"  {_snake_to_kebab(method_name):<20}", style="green")
        body.append(f"{doc}\n")
    body.append("\nRun ", style="dim")
    body.append(f"{prog} <command> --help", style="dim cyan")
    body.append(" for options.", style="dim")
    console.print(Panel(body, title=Text(prog, style="bold cyan"), border_style="cyan", padding=(1, 2)))
