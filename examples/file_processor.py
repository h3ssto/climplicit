from pathlib import Path

from rich.console import Console

from climplicit import command, tool

console = Console()


@tool("file-processor", desc="Process and inspect text files")
class FileProcessor:
    """A tool for processing and inspecting text files."""

    @command
    def convert(
        self,
        input_file: Path,
        output_file: Path,
        encoding: str = "utf-8",
        uppercase: bool = False,
        max_lines: int | None = None,
    ):
        """Convert a text file, optionally transforming its content."""
        lines = input_file.read_text(encoding=encoding).splitlines()
        if max_lines is not None:
            lines = lines[:max_lines]
        if uppercase:
            lines = [l.upper() for l in lines]
        output_file.write_text("\n".join(lines) + "\n", encoding=encoding)
        console.print(
            f"[green]Wrote {len(lines)} lines to[/green] [cyan]{output_file}[/cyan]"
        )

    @command
    def inspect(
        self,
        input_file: Path,
        encoding: str = "utf-8",
        verbose: bool = False,
    ):
        """Print metadata and a preview of a text file."""
        text = input_file.read_text(encoding=encoding)
        lines = text.splitlines()
        console.print(f"[bold]{input_file.name}[/bold]")
        console.print(f"  Lines:      {len(lines)}")
        console.print(f"  Characters: {len(text)}")
        console.print(f"  Encoding:   {encoding}")
        if verbose:
            console.print("\n[dim]--- preview (first 5 lines) ---[/dim]")
            for line in lines[:5]:
                console.print(f"  {line}")


if __name__ == "__main__":
    FileProcessor.main()
