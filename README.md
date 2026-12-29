# climplicit

`climplicit` turns a Python class into a command-line tool. The method signature is the interface: parameter names, type annotations and defaults become arguments and flags, so you never describe a parameter twice.

## Installation

climplicit needs Python 3.10 or newer.

```bash
pip install climplicit
```

To work on climplicit itself, run this in a clone of the repository:

```bash
pip install -e ".[dev]"
pytest
```

### Installing your tools

In an active virtual environment, this creates a script for every `@tool` class under a folder, so you can type `head` instead of `python head.py`:

```bash
climplicit-generate path/to/source
```

Add `--print-scripts` to get the `[project.scripts]` block for the `pyproject.toml` of a package you want to ship.

## How it works

`@tool` names the program and `@command` marks a method as something it can do:

```python
from pathlib import Path

from climplicit import command, tool


@tool("head")
class Head:
    """Print the first lines of files."""

    @command(pseudos={"header": "no-header"})
    def head(
        self,
        paths: list[Path],
        lines: int = 10,
        line_numbers: bool = False,
        header: bool = True,
    ):
        for path in paths:
            if header:
                print(f"==> {path} <==")
            for i, line in enumerate(path.read_text().splitlines()[:lines], 1):
                print(f"{i}: {line}" if line_numbers else line)


if __name__ == "__main__":
    Head.main()
```

```
$ python head.py --help
usage: head paths... [options]

│ Print the first lines of files.

positional arguments:
  paths

options:
  -h, --help                  show this help message and exit
  --lines INT                 [10]
  --line-numbers
  --no-header

$ python head.py a.txt b.txt --lines 1 --line-numbers
==> a.txt <==
1: alpha
==> b.txt <==
1: gamma

$ python head.py a.txt --lines ten
usage: head paths... [options]
head: error: argument --lines: invalid int value: 'ten'
```

Complete, runnable tools are in [`examples/`](https://github.com/h3ssto/climplicit/tree/main/examples).

## Parameters

A parameter without a default is positional, one with a default is a flag, and the annotation converts the value:

| Parameter | Command line |
|---|---|
| `path: Path` | `path` |
| `paths: list[Path]` | `paths...`, one or more |
| `lines: int = 10` | `--lines INT` |
| `tags: list[str] = None` | `--tags STR [STR ...]`, one or more |
| `t: int = 2` | `-t INT` |
| `line_numbers: bool = False` | `--line-numbers`, switches it on |
| `color: bool = True` | `--color`, switches it off |
| `force: bool` | `force`, one of `true`/`false`, `yes`/`no`, `1`/`0` |

A `bool` flag flips its default. For a parameter that defaults to `True`, rename the flag with `pseudos` so that it reads right, as `--no-header` does above; the function still receives `header=False`.

`X | None` is treated like `X`. Flags must be written out in full (`--line` is not `--lines`), and `-h` and `--help` are reserved.

## Options of `@command`

The help text of a command is its docstring, or `desc`. Everything else is a dictionary keyed by parameter name, or a list of names:

| Option | Effect | Example |
|---|---|---|
| `descs` | Help text of a parameter | `{"lines": "How many lines to print"}` |
| `shorts` | Adds a short flag | `{"lines": "n"}` gives `-n, --lines` |
| `longs` | Adds a long flag to a one-letter parameter | `{"t": "strength"}` gives `-t, --strength` |
| `pseudos` | Uses another name on the command line | `{"header": "no-header"}` |
| `metavars` | Replaces the value placeholder in the help | `{"lines": "N"}` shows `--lines N` instead of `--lines INT` |
| `hides` | Leaves parameters out of the help | `["debug"]` |
| `values` | Allowed values (a list or a function returning one), or a type | `{"encoding": ["utf-8", "latin-1"]}` |
| `validators` | Tests a value | `{"lines": lambda n: (n > 0, "must be positive")}` |

Choices are matched regardless of case and arrive in lowercase: with `["Fast"]`, `FAST` arrives as `"fast"`.

### Validators and checks

A validator sees one value, and for a list each item in turn. Rules about a whole list or about several parameters are `checks`, which name the parameters they want in their own signature:

```python
@command(
    checks=[
        lambda quiet, verbose: (not (quiet and verbose), "--quiet excludes --verbose"),
        lambda paths: (len(set(paths)) == len(paths), "a path is listed twice"),
    ],
)
def head(self, paths: list[Path], quiet: bool = False, verbose: bool = False): ...
```

Both return `(ok, message)` or raise `ValueError`. Checks also see defaults, so an option that wasn't given may arrive as `None`.

## Subcommands

Give a class several `@command` methods and each becomes a subcommand. With only one you don't type its name.

## Options that depend on a choice

Sometimes the valid flags depend on an argument: `zip` has a compression level, `tar` a compression method. A resolver maps the chosen value to a class, and the parameters of the named method on that class are added to the command:

```python
class Zip:
    @classmethod
    @command
    def options(cls, level: int = 6): ...


class Tar:
    @classmethod
    @command
    def options(cls, compression: str = "gz"): ...


FORMATS = {"zip": Zip, "tar": Tar}


@tool("pack")
class Pack:
    @command(
        values={"format": list(FORMATS)},
        resolvers={"format": (FORMATS.get, "options")},
    )
    def pack(self, format: str, output: Path, threads: int = 1, **options): ...
```

`pack zip out.zip --level 9` is valid, `pack tar out.tar --level 9` is not, and `pack zip --help` lists `--level`. The extra values arrive in `**options`. Options that come with a choice must follow it.

The resolved class also inherits the parameters of the command, and can adjust them:

- `hides` removes a parameter from the help, while it keeps its default.
- A parameter declared on both sides is taken from the resolved class, unless that class names it in `ignores`.
- A `cli_excludes` list on the class removes parameters that make no sense for that choice.

## Wrapping other programs

A command with `*args` passes on whatever it does not declare itself, plus everything after `--`:

```python
@command(verbatim=True)
def run(self, program: str, repeat: int = 1, *args): ...
```

With `verbatim=True`, the command's own options come first and everything after `program` is passed on untouched, the way `sudo` or `env` do it. In `timed --repeat 3 ls --help`, `--repeat` belongs to the tool and `--help` goes to `ls`. Without it, declared options are recognised anywhere before `--`.

## Errors and exit codes

A wrong argument prints the usage and exits with code 2. An exception raised by your command prints `Error: <message>` and exits with code 1. Return values are ignored, so call `sys.exit` for any other code.
