"""B9: the README and the guides in docs/ are true: every dropangle command and Python block runs as
written, with its shown output, and every link inside the repository leads to a file and a heading.
D7: the Chinese README says the same."""

from __future__ import annotations

import re
import shlex
import shutil
from collections import Counter
from pathlib import Path
from typing import NamedTuple

import matplotlib
import pytest
from conftest import IMAGES, REPO

from dropangle.cli import main

README = REPO / "README.md"
GUIDES = [README, *sorted(p for p in (REPO / "docs").glob("*.md") if p.name != "SPEC.md")]
CHINESE = REPO / "README.zh-CN.md"
PAGES = [*GUIDES, CHINESE, REPO / "CONTRIBUTING.md"]
PHOTOS = ("al-8ul-2.png", "cfrp-4ul-3.png")
"""The photos the README tells a reader to save in the folder photos."""
NOT_RUN = ("$ python -m pip install ", "$ python benchmark/", "$ python -m pytest")
"""How the commands start that the guides show but the tests do not run: they install dropangle, or
download and measure the benchmark's datasets."""
FENCED = re.compile(r"^```(\w*)\n(.*?)^```$", flags=re.S | re.M)
IN_REPO = re.compile(r"https://(?:github\.com/N1konikoni/dropangle/blob|raw\.githubusercontent\.com/N1konikoni/dropangle)"
                     r"/main/(.+)")


class Block(NamedTuple):
    """A code block of a page, and the output shown in the text block after it, if any."""

    page: str
    language: str
    body: str
    shown: str | None

    @property
    def name(self) -> str:
        return f"{self.page}: {self.body.splitlines()[0]}"


def _blocks(page: Path) -> list[Block]:
    found = [m.groups() for m in FENCED.finditer(page.read_text(encoding="utf-8"))]
    after = [*found[1:], ("", "")]
    return [Block(page.name, language, body, following if kind == "text" else None)
            for (language, body), (kind, following) in zip(found, after, strict=True)]


BLOCKS = [block for page in GUIDES for block in _blocks(page)]
CONSOLE = [b for b in BLOCKS if b.language == "console"]
COMMANDS = [b for b in CONSOLE if b.body.startswith("$ dropangle ")]
PYTHON = [b for b in BLOCKS if b.language == "python"]


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """The folder of a reader who has saved the two photos in photos and the example files beside it."""
    (tmp_path / "photos").mkdir()
    for name in PHOTOS:
        shutil.copy(IMAGES / name, tmp_path / "photos")
    for path in (REPO / "docs" / "examples").iterdir():
        shutil.copy(path, tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_every_block_is_checked():
    """No example slips through: each is run below, listed in NOT_RUN, or compared with its file."""
    assert len(COMMANDS) >= 10 and len(PYTHON) >= 5
    for block in CONSOLE:
        lines = block.body.splitlines()
        assert len(lines) == 1 if block in COMMANDS else all(line.startswith(NOT_RUN) for line in lines)
    texts = [b for b in BLOCKS if b.language == "text"]
    assert len(texts) == sum(b.shown is not None for b in (*COMMANDS, *PYTHON))
    assert {b.language for b in BLOCKS} <= {"console", "python", "text", "csv", "math"}
    example = (REPO / "docs" / "examples" / "overrides.csv").read_text(encoding="utf-8")
    assert all(b.body == example for b in BLOCKS if b.language == "csv")


@pytest.mark.parametrize("block", COMMANDS, ids=lambda b: b.name)
def test_commands(block: Block, workdir, capsys):
    argv = shlex.split(block.body.removeprefix("$ dropangle "))
    if argv[0] == "pick":
        matplotlib.use("Agg")
        assert main(argv) == 2 and "needs a window" in capsys.readouterr().err
        return
    assert main(argv) == 0
    printed = capsys.readouterr()
    assert not printed.err
    if block.shown is not None:
        assert printed.out == block.shown


@pytest.mark.parametrize("block", PYTHON, ids=lambda b: f"{b.page}: {b.body.count(chr(10))} lines")
def test_python_blocks(block: Block, workdir, capsys):
    exec(compile(block.body, block.page, "exec"), {"__name__": "__main__"})
    assert capsys.readouterr().out == (block.shown or "")


def _links(page: Path) -> list[str]:
    text = re.sub(r"`[^`\n]*`", "", FENCED.sub("", page.read_text(encoding="utf-8")))
    return re.findall(r"\]\(([^)\s]+)\)", text)


def _anchors(page: Path) -> set[str]:
    """The anchors GitHub gives the page's headings."""
    headings = re.findall(r"^#+ (.+)$", FENCED.sub("", page.read_text(encoding="utf-8")), flags=re.M)
    return {re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-") for heading in headings}


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(REPO).as_posix())
def test_links_inside_the_repository(page: Path):
    links = _links(page)
    assert links
    for link in links:
        inside = IN_REPO.fullmatch(link)
        if inside is None and link.startswith("https://"):
            continue
        assert inside or page != README, f"{link}: PyPI shows the README too, where a relative link leads nowhere"
        path, _, anchor = (inside[1] if inside else link).partition("#")
        target = (REPO if inside else page.parent) / path if path else page
        assert target.exists(), link
        assert not anchor or anchor in _anchors(target), link


def test_readmes_have_the_same_commands_and_output():
    assert [b[1:] for b in _blocks(README)] == [b[1:] for b in _blocks(CHINESE)]


def _sections(page: Path) -> list[str]:
    """The page's text from heading to heading, without its code blocks and the addresses of its links."""
    text = re.sub(r"\]\([^)]*\)", "]", FENCED.sub("", page.read_text(encoding="utf-8")))
    return re.split(r"^## .*$", text, flags=re.M)


def test_readmes_have_the_same_figures():
    """Section by section, as the order of words within a sentence differs, and row by row in tables."""
    english, chinese = _sections(README), _sections(CHINESE)
    assert len(english) == len(chinese)
    for ours, theirs in zip(english, chinese, strict=True):
        figures = [Counter(re.findall(r"\d+(?:\.\d+)?", text)) for text in (ours, theirs)]
        assert figures[0] == figures[1], ours[:80]
        rows = [[re.findall(r"\d+(?:\.\d+)?", row) for row in re.findall(r"^\|.*", text, flags=re.M)]
                for text in (ours, theirs)]
        assert rows[0] == rows[1]
        code = [Counter(re.findall(r"`[^`\n]+`", text)) for text in (ours, theirs)]
        assert code[0] == code[1]


def test_readmes_link_to_the_same_places():
    def places(page: Path) -> list[str]:
        inside = [IN_REPO.fullmatch(link) for link in _links(page)]
        links = [m[1] if m else link.removesuffix("?lang=zh").replace(".zh-CN.gif", ".gif")
                 for m, link in zip(inside, _links(page), strict=True)]
        return [link for link in links if not link.startswith("README")]

    assert places(README) == places(CHINESE)
