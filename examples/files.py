"""Subcommands, lists, choices and validators: files.py checksum README.md"""

import hashlib
from pathlib import Path

from climplicit import command, tool


@tool("files", desc="Inspect files.")
class Files:
    @command(
        descs={"paths": "Files to hash", "algorithm": "Hash function"},
        values={"algorithm": ["sha256", "sha1", "md5"]},
        shorts={"algorithm": "a"},
    )
    def checksum(self, paths: list[Path], algorithm: str = "sha256"):
        """Print a checksum for each file."""
        for path in paths:
            digest = hashlib.new(algorithm, path.read_bytes()).hexdigest()
            print(f"{digest}  {path}")

    @command(
        descs={"path": "File to read", "lines": "Number of lines"},
        validators={"lines": lambda n: (n > 0, "must be positive")},
        shorts={"lines": "n"},
    )
    def head(self, path: Path, lines: int = 10):
        """Print the first lines of a file."""
        for line in path.read_text().splitlines()[:lines]:
            print(line)


if __name__ == "__main__":
    Files.main()
