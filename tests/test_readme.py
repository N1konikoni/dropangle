"""B9: every dropangle command and Python block in README.md runs as written, with its shown output."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys

import pytest
from conftest import IMAGES, REPO

README = (REPO / "README.md").read_text(encoding="utf-8")
BLOCKS = re.findall(r"```(\w+)\n(.*?)```", README, flags=re.S)
COMMANDS = [line[2:] for lang, body in BLOCKS if lang == "console"
            for line in body.splitlines() if line.startswith("$ dropangle ")]
PYTHON = [body for lang, body in BLOCKS if lang == "python"]
SHOWN_OUTPUT = {BLOCKS[i][1]: BLOCKS[i + 1][1] for i in range(len(BLOCKS) - 1)
                if BLOCKS[i][0] in ("python", "console") and BLOCKS[i + 1][0] == "text"}


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    shutil.copytree(IMAGES, tmp_path / "benchmark" / "images")
    shutil.copytree(REPO / "docs" / "examples", tmp_path / "docs" / "examples")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_readme_has_examples():
    assert len(COMMANDS) >= 5 and len(PYTHON) >= 2 and len(SHOWN_OUTPUT) >= 3


@pytest.mark.parametrize("command", COMMANDS)
def test_readme_commands(command, workdir):
    argv = [sys.executable, "-m", "dropangle", *shlex.split(command)[1:]]
    env = {**os.environ, "PYTHONPATH": str(REPO), "MPLBACKEND": "Agg"}
    done = subprocess.run(argv, cwd=workdir, env=env, capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stderr
    block = next(body for lang, body in BLOCKS if lang == "console" and f"$ {command}\n" in body)
    if block in SHOWN_OUTPUT:
        assert done.stdout.rstrip() == SHOWN_OUTPUT[block].rstrip()


@pytest.mark.parametrize("code", PYTHON)
def test_readme_python_blocks(code, workdir, capsys):
    exec(compile(code, "README.md", "exec"), {"__name__": "__readme__"})
    if code in SHOWN_OUTPUT:
        assert capsys.readouterr().out.rstrip() == SHOWN_OUTPUT[code].rstrip()
