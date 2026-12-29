"""Options that depend on a choice: pack.py zip out.zip examples --level 9"""

import tarfile
import zipfile
from pathlib import Path

from climplicit import command, tool


def _files(sources):
    for source in sources:
        yield from (p for p in sorted(source.rglob("*")) if p.is_file()) if source.is_dir() else [source]


class Zip:
    @classmethod
    @command(descs={"level": "Compression level, 0-9"})
    def options(cls, level: int = 6): ...

    @staticmethod
    def write(output, sources, level):
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=level) as archive:
            for path in _files(sources):
                archive.write(path)


class Tar:
    @classmethod
    @command(
        descs={"compression": "Compression method"},
        values={"compression": ["gz", "bz2", "xz"]},
    )
    def options(cls, compression: str = "gz"): ...

    @staticmethod
    def write(output, sources, compression):
        with tarfile.open(output, f"w:{compression}") as archive:
            for path in _files(sources):
                archive.add(path)


FORMATS = {"zip": Zip, "tar": Tar}


@tool("pack")
class Pack:
    """Pack files into an archive. Run `pack zip --help` to see a format's options."""

    @command(
        descs={"format": "Archive format", "output": "Archive to create", "sources": "Files and folders"},
        values={"format": list(FORMATS)},
        resolvers={"format": (FORMATS.get, "options")},
    )
    def pack(self, format: str, output: Path, sources: list[Path], **options):
        # The chosen format's options arrive in **options.
        FORMATS[format].write(output, sources, **options)
        print(f"wrote {output}")


if __name__ == "__main__":
    Pack.main()
