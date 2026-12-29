"""Forwarding arguments to another program: timed.py -r 3 python -c pass"""

import subprocess
import time

from climplicit import command, tool


@tool("timed")
class Timed:
    """Run a program and report how long it takes."""

    @command(
        descs={"program": "Program to run", "args": "Arguments for the program"},
        shorts={"repeat": "r"},
        verbatim=True,
    )
    def run(self, program: str, repeat: int = 1, *args):
        for _ in range(repeat):
            start = time.perf_counter()
            subprocess.run([program, *args], check=True)
            print(f"{time.perf_counter() - start:.3f}s")


if __name__ == "__main__":
    Timed.main()
