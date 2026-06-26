# climplicit

Derive CLI tools implicitly from Python class definitions. Decorate a class with `@tool`, mark methods with `@command`, and the CLI is derived from type annotations automatically.

## Defining a tool

```python
from climplicit import command, tool
from pathlib import Path

@tool("file-processor", desc="Process and inspect text files")
class FileProcessor:
    """Process and inspect text files."""

    @command
    def convert(self, input_file: Path, output_file: Path, encoding: str = "utf-8", uppercase: bool = False):
        """Convert a text file, optionally transforming its content."""
        ...

    @command
    def inspect(self, input_file: Path, verbose: bool = False):
        """Print metadata and a preview of a text file."""
        ...
```

```
$ file-processor --help
╭──────────────────────── file-processor ─────────────────────────╮
│  Process and inspect text files.                                 │
│                                                                  │
│  Usage: file-processor <command> [options]                       │
│                                                                  │
│  Commands:                                                       │
│    convert    Convert a text file, optionally transforming its   │
│               content.                                           │
│    inspect    Print metadata and a preview of a text file.       │
│                                                                  │
│  Run file-processor <command> --help for options.                │
╰──────────────────────────────────────────────────────────────────╯

$ file-processor convert --help
usage: file-processor convert input-file output-file [options]

options:
  --encoding STR    (default: 'utf-8')
  --uppercase
```

## How annotations map to CLI behaviour

| Parameter | CLI |
|---|---|
| `name: str` | positional `name` (required) |
| `path: Path` | positional `path` (required) |
| `count: int = 10` | `--count INT` (default: 10) |
| `verbose: bool = False` | `--verbose` flag |
| `limit: int \| None = None` | `--limit INT` (default: None) |

- `snake_case` names become `--kebab-case` flags automatically
- Parameters without type annotations have their type inferred from the default value
- `*args` and `**kwargs` are silently ignored
- Both regular methods and `@classmethod` methods are supported

## Single-command shortcut

If a tool defines only one `@command`, the subcommand layer is skipped entirely:

```python
@tool("greet")
class Greeter:
    @command
    def hello(self, name: str, loud: bool = False):
        """Greet someone."""
        ...
```

```
$ greet --name World --loud   # no "hello" subcommand needed
```

## Installing tools into a venv

climplicit writes scripts directly into the active venv's `bin/` on demand — no hardcoded entry points, no reinstall loop.

```bash
climplicit-generate install --folder <source-root>
```

`<source-root>` is the directory containing your packages (equivalent to `where` in `find_namespace_packages`). Sibling directories at the same level are also added to `sys.path`, so shared packages like `util/` resolve correctly.

Re-run whenever you add a new `@tool` class.

### Automating with a hatchling build hook

To run `climplicit-generate install` automatically on `pip install -e .`, add a `hatch_build.py` to your project root:

```python
# hatch_build.py
import os
from pathlib import Path
from hatchling.builders.hooks.plugin.interface import BuildHookInterface

class CustomBuildHook(BuildHookInterface):
    def initialize(self, version, build_data):
        if version != "editable" or not os.environ.get("VIRTUAL_ENV"):
            return
        from climplicit.generate import _discovered, _load_folder
        from climplicit.core import _install_venv_script
        _load_folder(Path(self.config.get("folder", self.root)))
        for name, entry in _discovered().items():
            _install_venv_script(name, entry["cls"])
            print(f"climplicit: installed {name}")
```

```toml
# pyproject.toml
[tool.hatch.build.hooks.custom]
folder = "plugins"
```

## Packaging for distribution

For publishing, generate the `[project.scripts]` block from your annotated classes:

```bash
climplicit-generate scripts --folder <source-root>
```

Paste the output into your `pyproject.toml`. The hatchling metadata hook can also do this automatically at build time — see below.

### Hatchling metadata hook (auto entry points on pip install)

```toml
[build-system]
requires = ["hatchling", "climplicit"]  # climplicit must be here
build-backend = "hatchling.build"

[project]
dynamic = ["scripts"]

[tool.hatch.metadata.hooks.climplicit]
where = "plugins"   # optional, defaults to project root
```

> `climplicit` must appear in `[build-system] requires`, not only in `[project] dependencies`. Build dependencies are installed in pip's isolated build environment before the hook runs; runtime dependencies are not.

## Before climplicit is on PyPI

Until climplicit is published, `pip install -e .` won't find it in the isolated build environment. Workaround:

```bash
pip install -e /path/to/climplicit       # install climplicit into your venv first
pip install --no-build-isolation -e .    # reuse the active venv for building
```

Or use the helper script:

```bash
/path/to/climplicit/scripts/dev-install.sh /path/to/your/project
```
