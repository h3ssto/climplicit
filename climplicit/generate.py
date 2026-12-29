from __future__ import annotations

import importlib
import os
import pkgutil
import sys
from pathlib import Path

from rich.console import Console
from rich.syntax import Syntax

from climplicit.core import REGISTRY, command, tool

console = Console()


def _find_source_root(cls) -> Path | None:
    """Return the sys.path entry that contains the module defining *cls*, or None."""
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
    """Write (or overwrite) an executable wrapper script into the active venv's bin/."""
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


def _load_folder(where: Path) -> None:
    """Import all packages under *where*, adding *where* and its parent to sys.path."""
    where = where.resolve()
    sys.path.insert(0, str(where.parent))  # sibling packages resolvable
    sys.path.insert(0, str(where))  # packages inside folder resolvable
    errors: list[str] = []
    for info in pkgutil.walk_packages(
        path=[str(where)], onerror=lambda n: errors.append(n)
    ):
        try:
            importlib.import_module(info.name)
        except Exception as e:
            errors.append(f"{info.name}: {e}")
    for err in errors:
        console.print(f"[dim yellow]warning:[/dim yellow] {err}")


def _discovered() -> dict:
    """Return REGISTRY entries, excluding climplicit's own tool."""
    return {k: v for k, v in REGISTRY.items() if k != "climplicit-generate"}


@tool(
    "climplicit-generate",
    desc="(Re)create venv entry-point scripts for all `@tool` classes in a source folder.",
)
class GenerateCLI:
    @command(
        descs={
            "folder": "Source root containing your packages",
            "print_scripts": "Also print a [project.scripts] block",
        },
    )
    def install(
        self,
        folder: str,
        print_scripts: bool = False,
    ):
        """(Re)create venv scripts for @tool classes in the given folder."""
        if not os.environ.get("VIRTUAL_ENV"):
            console.print("[bold red]No active venv.[/bold red] Activate one first.")
            sys.exit(1)
        if not Path(folder).is_dir():
            console.print(f"[bold red]Not a folder:[/bold red] {folder}")
            sys.exit(1)
        _load_folder(Path(folder))
        found = _discovered()
        if not found:
            console.print("[yellow]No @tool-decorated classes found.[/yellow]")
            sys.exit(0)
        for name, entry in found.items():
            _install_venv_script(name, entry["cls"])
            console.print(f"[green]installed[/green] [cyan]{name}[/cyan]")
        if print_scripts:
            lines = ["[project.scripts]"]
            for name, entry in found.items():
                lines.append(f'{name} = "{entry["entry_point"]}"')
            console.print(
                "\n[bold]Add to your [cyan]pyproject.toml[/cyan]:[/bold]\n"
            )
            console.print(
                Syntax("\n".join(lines), "toml", theme="monokai", padding=(1, 2))
            )
