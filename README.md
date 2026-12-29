# climplicit

`climplicit` turns a Python class or function into a command-line tool. The method signature is the interface: parameter names, type annotations and defaults become arguments and flags.

With Python's `argparse`, you describe every parameter twice, once in the parser and once in the function that receives it, and you keep the two in step. With climplicit you write the function, decorate it, and get more flexibility on top.

## Installation and development

climplicit needs Python 3.10 or newer. From a clone of this repository:

```bash
pip install .              # to use it
pip install -e ".[dev]"    # to work on it
pytest
```

Complete, runnable tools are in [`examples/`](https://github.com/h3ssto/climplicit/tree/main/examples).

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

The help text, type conversion and error messages come with it:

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

$ python head.py a.txt b.txt --lines 1 --no-header
alpha
gamma

$ python head.py a.txt --lines ten
usage: head paths... [options]
head: error: argument --lines: invalid int value: 'ten'
```

A parameter without a default is positional, one with a default is a flag, and the annotation converts the value:

| Parameter | Command line |
|---|---|
| `path: Path` | `path` |
| `paths: list[Path]` | `paths...`, one or more |
| `lines: int = 10` | `--lines INT` |
| `tags: list[str] = None` | `--tags STR [STR ...]`, one or more |
| `t: int = 2` | `-t INT`; add a long name with `longs` |
| `line_numbers: bool = False` | `--line-numbers`, switches it on |
| `header: bool = True` with `pseudos` | `--no-header`, switches it off |

A required `bool` takes its value on the command line: `true`/`false`, `yes`/`no` or `1`/`0`. `X | None` is treated like `X`. `-h` and `--help` belong to the help, so a flag can't use them.

A `bool` flag flips its default, so `--line-numbers` switches something on. To switch something off, keep the signature natural (`header: bool = True`) and mask the name on the command line with `pseudos`: the user types `--no-header`, and the function receives `header=False`.

### Adding what a signature can't say

Help texts, short flags, choices and validation go into `@command`:

```python
@command(
    descs={"lines": "How many lines to print"},
    shorts={"lines": "n"},
    values={"encoding": ["utf-8", "latin-1"]},
    validators={"lines": lambda n: (n > 0, "must be positive")},
)
def head(self, path: Path, lines: int = 10, encoding: str = "utf-8"): ...
```

The help text of a command is its docstring, or `desc`. There is also `metavars`, for another placeholder in the help, and `hides`, to leave a parameter out of it.

`values` takes a list, a function returning one, or a type. Choices are matched regardless of case, and your function receives them in lowercase: with `["Fast"]`, both `FAST` and `Fast` arrive as `"fast"`.

Options have to be written out: abbreviations such as `--line` for `--lines` are not accepted.

A validator sees one value, and for a list each item in turn. Validators and checks return `(ok, message)` or raise `ValueError`. Rules about a whole list or about several parameters are `checks`. A check names the parameters it wants in its own signature:

```python
@command(
    checks=[
        lambda quiet, verbose: (not (quiet and verbose), "--quiet excludes --verbose"),
        lambda paths: (len(set(paths)) == len(paths), "a path is listed twice"),
    ],
)
def head(self, paths: list[Path], quiet: bool = False, verbose: bool = False): ...
```

A failed check is reported like any other wrong argument. Checks run whether or not an option was given, so they also see defaults: in the example above, an unset `list[str] = None` would arrive as `None`.

### Errors and exit codes

A wrong argument prints the usage and exits with code 2. An exception raised by your command prints `Error: <message>` and exits with code 1. Return values are ignored, so call `sys.exit` for any other code.

### Subcommands

Give a class several `@command` methods and each becomes a subcommand. With only one, as above, you don't type its name.

### Options that depend on a choice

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

`pack zip out.zip --level 9` is valid, `pack tar out.tar --level 9` is not, and `pack zip --help` lists `--level`. The extra values arrive in `**options`.

Options of the command may stand anywhere. Options that come with a choice must follow it, as they only exist once it is made.

The resolved class also inherits the parameters of the command, and can adjust them. `hides` removes those it has no use for from the help, while they keep their defaults:

```python
class Tar:
    @classmethod
    @command(hides=["threads"])
    def options(cls, compression: str = "gz"): ...
```

A parameter declared on both sides is taken from the resolved class, unless that class names it in `ignores`. A `cli_excludes` list on the class removes parameters that make no sense for that choice.

### Wrapping other programs

A command with `*args` passes on whatever it does not declare itself, plus everything after `--`:

```python
@command(verbatim=True)
def run(self, program: str, repeat: int = 1, *args): ...
```

With `verbatim=True`, as above, the command's own options come first and everything after `program` is passed on untouched, the way `sudo` or `env` do it. In `timed --repeat 3 ls --help`, `--repeat` belongs to the tool and `--help` goes to `ls`.

Without it, declared options are recognised anywhere before `--`, and `--help` describes your tool.

## Installing your tools

In an active virtual environment, this creates a script for every `@tool` class under a folder, so you can type `head` instead of `python head.py`:

```bash
climplicit-generate path/to/source
```

Add `--print-scripts` to get the `[project.scripts]` block for the `pyproject.toml` of a package you want to ship.
