from __future__ import annotations

import importlib
import os
import pkgutil
import sys
from pathlib import Path

from rich.console import Console
from rich.syntax import Syntax

from climplicit.core import REGISTRY, _install_venv_script, command, tool

console = Console()


def _load_folder(where: Path) -> None:
    where = where.resolve()
    sys.path.insert(0, str(where.parent))  # siblings (e.g. util/) resolvable
    sys.path.insert(0, str(where))         # packages inside folder resolvable
    errors: list[str] = []
    for info in pkgutil.walk_packages(path=[str(where)], onerror=lambda n: errors.append(n)):
        try:
            importlib.import_module(info.name)
        except Exception as e:
            errors.append(f"{info.name}: {e}")
    for err in errors:
        console.print(f"[dim yellow]warning:[/dim yellow] {err}")


def _discovered() -> dict:
    return {k: v for k, v in REGISTRY.items() if k != "climplicit-generate"}


@tool("climplicit-generate", desc="climplicit developer tools")
class GenerateCLI:
    """Tools for working with climplicit-based projects."""

    @command
    def scripts(self, folder: str = "."):
        """Print the [project.scripts] block for @tool classes in the given folder."""
        _load_folder(Path(folder))
        found = _discovered()
        if not found:
            console.print("[yellow]No @tool-decorated classes found.[/yellow]")
            sys.exit(0)
        lines = ["[project.scripts]"]
        for name, entry in found.items():
            lines.append(f'{name} = "{entry["entry_point"]}"')
        console.print("\n[bold]Add to your [cyan]pyproject.toml[/cyan]:[/bold]\n")
        console.print(Syntax("\n".join(lines), "toml", theme="monokai", padding=(1, 2)))

    @command
    def install(self, folder: str = "."):
        """(Re)create venv scripts for @tool classes in the given folder."""
        if not os.environ.get("VIRTUAL_ENV"):
            console.print("[bold red]No active venv.[/bold red] Activate one first.")
            sys.exit(1)
        _load_folder(Path(folder))
        found = _discovered()
        if not found:
            console.print("[yellow]No @tool-decorated classes found.[/yellow]")
            sys.exit(0)
        for name, entry in found.items():
            _install_venv_script(name, entry["cls"])
            console.print(f"[green]installed[/green] [cyan]{name}[/cyan]")
