"""The programs in examples/ work as their docstrings say."""

import subprocess
import sys
from pathlib import Path

import pytest

EXAMPLES = Path(__file__).parent.parent / "examples"


def example(script, *argv, cwd):
    return subprocess.run(
        [sys.executable, EXAMPLES / script, *argv], cwd=cwd, capture_output=True, text=True, check=True
    ).stdout


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "data.txt").write_text("one\ntwo\n")
    return tmp_path


@pytest.mark.parametrize(
    "script, argv, expected",
    [
        ("greet.py", ["Ada", "--times", "2"], "Hello, Ada!\nHello, Ada!\n"),
        ("files.py", ["head", "data.txt", "-n", "1"], "one\n"),
        ("files.py", ["checksum", "data.txt", "-a", "md5"], "  data.txt\n"),
        ("pack.py", ["zip", "out.zip", "data.txt", "--level", "9"], "wrote out.zip\n"),
        ("pack.py", ["tar", "out.tar", "data.txt", "--compression", "xz"], "wrote out.tar\n"),
        ("timed.py", ["-r", "2", sys.executable, "-c", "print('ran')"], "ran\n"),
    ],
)
def test_example(folder, script, argv, expected):
    assert expected in example(script, *argv, cwd=folder)
