"""Put the demo site together: python demo/build.py [FOLDER]  (default out/site)

The page needs a web server, for example: python -m http.server -d out/site
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path[:0] = [str(REPO), str(HERE)]  # this dropangle, not an installed one

import app  # noqa: E402

from dropangle import LIQUIDS, __version__  # noqa: E402

PAGE = ("index.html", "style.css", "page.js", "worker.js")
PHOTOS = REPO / "benchmark" / "images"
SAMPLES = (
    ("clean", "al-8ul-2.png", ("--volume-ul", "8")),
    ("edge", "al-12ul-4.png", ("--volume-ul", "12")),
    ("gravity", "al-4ul-6.png", ()),
)
"""The examples of the page: name, photo and options. page.js says what each shows; the last two give a warning."""


def flag_texts() -> dict[str, str]:
    """What each warning and note means, from the tables of docs/results.md."""
    text = (REPO / "docs" / "results.md").read_text(encoding="utf-8")
    text = text[text.index("\n## Warnings\n"):text.index("\n## The CSV\n")]
    rows = re.findall(r"^\| `(\w+)` \| (.+) \|$", text, flags=re.M)
    return {flag: meaning.replace("`", "") for flag, meaning in rows}


def build(site: Path) -> None:
    (site / "photos").mkdir(parents=True, exist_ok=True)
    for name in PAGE:
        shutil.copyfile(HERE / name, site / name)
    shutil.copyfile(REPO / "docs" / "demo.png", site / "preview.png")
    with zipfile.ZipFile(site / "dropangle.zip", "w", zipfile.ZIP_DEFLATED) as z:
        z.write(HERE / "app.py", "app.py")
        for path in sorted((REPO / "dropangle").glob("*.py")):
            z.write(path, f"dropangle/{path.name}")

    samples = []
    for key, photo, options in SAMPLES:
        shutil.copyfile(PHOTOS / photo, site / "photos" / photo)
        result = app.run(PHOTOS / photo, [*options])
        samples.append({"key": key, "name": photo, "options": options, "result": result})
    data = {"version": __version__, "liquids": list(LIQUIDS), "flags": flag_texts(), "samples": samples}
    (site / "data.json").write_text(json.dumps(data, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "out" / "site"
    build(target)
    print(f"built {target}")
