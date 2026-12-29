"""climplicit-generate, run in a subprocess as it changes sys.path and imports."""

import os
import subprocess
import sys

import pytest

SOURCE = '''
from climplicit import command, tool

@tool("hello-tool")
class Hello:
    @command
    def hello(self, name: str):
        print("hello", name)
'''


@pytest.fixture
def project(tmp_path):
    """A source folder with one package and one broken module, and a fake venv."""
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(SOURCE)
    (tmp_path / "src" / "broken.py").write_text("raise RuntimeError('broken')")
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    return tmp_path


def generate(project, *argv, venv=True):
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env["COLUMNS"] = "200"
    if venv:
        env["VIRTUAL_ENV"] = str(project / "venv")
    code = "from climplicit.generate import GenerateCLI; GenerateCLI.main()"
    return subprocess.run([sys.executable, "-c", code, *argv], env=env, capture_output=True, text=True)


def test_installs_a_working_script(project):
    result = generate(project, str(project / "src"), "--print-scripts")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "installed hello-tool" in result.stdout
    assert 'hello-tool = "pkg:Hello.main"' in result.stdout
    assert "broken" in result.stdout  # reported, not fatal

    script = project / "venv" / "bin" / "hello-tool"
    assert os.access(script, os.X_OK)
    called = subprocess.run([sys.executable, script, "Ada"], capture_output=True, text=True)
    assert called.stdout == "hello Ada\n"


def test_nothing_to_install(project):
    (project / "empty").mkdir()
    result = generate(project, str(project / "empty"))
    assert result.returncode == 0
    assert "No @tool" in result.stdout


@pytest.mark.parametrize(
    "folder, venv, message",
    [("missing", True, "Not a folder"), ("src", False, "No active venv")],
)
def test_refuses(project, folder, venv, message):
    result = generate(project, str(project / folder), venv=venv)
    assert result.returncode == 1
    assert message in result.stdout
