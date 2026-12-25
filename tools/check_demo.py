"""Use the demo page the way a visitor does, in a real Chrome, and compare it with the dropangle command.

    python tools/check_demo.py [--gif docs/demo.gif --png docs/demo.png | --gif docs/demo.zh-CN.gif --lang zh]

Builds the site, serves it on this computer and drives a headless Chrome. Needs Chrome or Chromium
(set CHROME to its path if it is not found) and `pip install websocket-client`. The page fetches Python
from cdn.jsdelivr.net, so it also needs the internet.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import csv
import functools
import http.server
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import websocket
from PIL import Image, ImageOps

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO), str(REPO / "demo"), str(REPO / "tools")]

import build  # noqa: E402
import synth  # noqa: E402

from dropangle.types import INFORMATIONAL_FLAGS  # noqa: E402

CHROMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome",
           "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
           r"C:\Program Files\Google\Chrome\Application\chrome.exe")
PYTHON_FILES = re.search(r'"(https://.+?/)"', (REPO / "demo" / "worker.js").read_text(encoding="utf-8"))[1]
PYODIDE = {"pyodide.mjs", "pyodide-lock.json", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip"}
OWN = REPO / "benchmark" / "images" / "cfrp-4ul-3.png"
TWO_DROPS = REPO / "docs" / "examples" / "two-drops.png"
FILM = 1180, 900
FILM_COLOURS = ("#338ced", "#e76624", "#ee945f", "#00a888", "#1b64be", "#b3261e", "#fdf0ee", "#f5f6f7", "#5d6166")
"""The colours of the page's lines and labels, which cover too little of it to enter a palette by themselves."""


class Page:
    """One tab of a headless Chrome, over the DevTools protocol."""

    def __init__(self, url: str, profile: str):
        chrome = os.environ.get("CHROME") or next(filter(None, map(shutil.which, CHROMES)), None)
        if chrome is None:
            sys.exit("Chrome not found; set CHROME to its path")
        self.process = subprocess.Popen(
            [chrome, "--headless=new", "--remote-debugging-port=0", "--remote-allow-origins=*", "--no-first-run",
             f"--user-data-dir={profile}", "--hide-scrollbars", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        port_file = Path(profile) / "DevToolsActivePort"
        port, path = wait(lambda: port_file.exists() and port_file.read_text().split(), "Chrome to start")
        browser = websocket.create_connection(f"ws://127.0.0.1:{port}{path}", timeout=60)

        def first_tab() -> dict | None:
            browser.send(json.dumps({"id": 1, "method": "Target.getTargets"}))
            return next((t for t in json.loads(browser.recv())["result"]["targetInfos"] if t["type"] == "page"), None)

        target = wait(first_tab, "a tab")
        browser.close()
        self.ws = websocket.create_connection(f"ws://127.0.0.1:{port}/devtools/page/{target['targetId']}", timeout=60)
        self.last_id = 0
        self.requests: list[dict] = []
        self.received = 0
        self.photo_size = (1280, 960)
        self.problems: list[str] = []
        for domain in ("Page", "Runtime", "DOM"):
            self.call(f"{domain}.enable")
        self.call("Target.setAutoAttach", autoAttach=True, waitForDebuggerOnStart=True, flatten=True)
        self.call("Network.enable")
        self.open(url)

    def send(self, method: str, session: str | None = None, **params) -> int:
        self.last_id += 1
        self.ws.send(json.dumps({"id": self.last_id, "method": method, "params": params}
                                | ({"sessionId": session} if session else {})))
        return self.last_id

    def call(self, method: str, **params) -> dict:
        sent = self.send(method, **params)
        while True:
            message = json.loads(self.ws.recv())
            if message.get("id") == sent:
                if "error" in message:
                    raise RuntimeError(f"{method}: {message['error']}")
                return message["result"]
            self._event(message)

    def _event(self, message: dict) -> None:
        method, params = message.get("method"), message.get("params", {})
        if method == "Target.attachedToTarget":  # the worker: watch its requests from its first one on
            for m in ("Network.enable", "Runtime.enable", "Runtime.runIfWaitingForDebugger"):
                self.send(m, params["sessionId"])
        elif method == "Network.requestWillBeSent":
            self.requests.append(params["request"])
        elif method == "Network.webSocketCreated":
            self.requests.append({"method": "WebSocket", "url": params["url"]})
        elif method == "Network.loadingFinished":
            self.received += params["encodedDataLength"]
        elif method == "Runtime.exceptionThrown":
            self.problems.append(params["exceptionDetails"].get("exception", {}).get("description", str(params)))
        elif method == "Runtime.consoleAPICalled" and params["type"] in ("error", "warning"):
            self.problems.append(str([a.get("value") for a in params["args"]]))

    def js(self, code: str):
        out = self.call("Runtime.evaluate", expression=f"(async () => {{ {code} }})()", awaitPromise=True,
                        returnByValue=True)
        if "exceptionDetails" in out:
            raise RuntimeError(out["exceptionDetails"]["exception"]["description"])
        return out["result"].get("value")

    def open(self, url: str) -> None:
        self.call("Page.navigate", url=url)
        wait(lambda: self.js("return document.body?.dataset.ready !== undefined"), "the page")

    def size(self, width: int, height: int, dark: bool = False, scale: float = 1) -> None:
        self.call("Emulation.setDeviceMetricsOverride", width=width, height=height, deviceScaleFactor=scale,
                  mobile=width < 600)
        self.call("Emulation.setEmulatedMedia",
                  features=[{"name": "prefers-color-scheme", "value": "dark" if dark else "light"}])

    def click(self, selector: str) -> None:
        self.js(f"document.querySelector({json.dumps(selector)}).click()")

    def text(self, selector: str) -> str:
        return self.js(f"return document.querySelector({json.dumps(selector)}).innerText")

    def fill(self, **values: object) -> None:
        for name, value in values.items():
            field = "checked" if isinstance(value, bool) else "value"
            self.js(f"const field = document.getElementById({json.dumps(name.replace('_', '-'))});"
                    f"field.{field} = {json.dumps(value)}; field.dispatchEvent(new Event('input', {{bubbles: true}}));")

    def example(self, name: str) -> None:
        """Click an example and wait until it is shown."""
        self.click(f"[data-sample={name}]")
        photo = next(photo for sample, photo, _ in build.SAMPLES if sample == name)
        self.photo_size = upright_size(build.PHOTOS / photo)
        wait(lambda: self.js("return document.querySelector('#command').textContent.split('\\n')[0]"
                             f".includes({json.dumps(photo)})"), f"the example {name}")

    def choose_file(self, path: Path) -> None:
        """Choose a photo of one's own, which the page then measures at once."""
        self.photo_size = upright_size(path)
        root = self.call("DOM.getDocument")["root"]["nodeId"]
        node = self.call("DOM.querySelector", nodeId=root, selector="#file")["nodeId"]
        self.call("DOM.setFileInputFiles", nodeId=node, files=[str(path)])
        wait(lambda: self.text("#file-name") == path.name, f"{path.name} to be opened")
        self.wait_for_result()

    def drop(self, path: Path) -> None:
        """Drag a file or folder onto the page."""
        for step in ("dragEnter", "dragOver", "drop"):
            self.call("Input.dispatchDragEvent", type=step, x=300, y=300,
                      data={"items": [], "files": [str(path)], "dragOperationsMask": 1})

    def measure(self) -> None:
        self.click("#run")
        self.wait_for_result()

    def wait_until_idle(self) -> None:
        wait(lambda: self.js("return document.querySelector('.result').ariaBusy === 'false'"), "the measurement", 180)

    def wait_for_result(self) -> None:
        self.wait_until_idle()
        if problem := self.text("#status") or not self.result()["cells"] and not self.result()["failed"]:
            raise RuntimeError(f"{problem} {self.text('#reading')}")

    def result(self) -> dict:
        """What the page shows: the cells of the table, the names of the flags, the command and its output."""
        return self.js("""
            const command = document.querySelector("#command").textContent;
            return {
              cells: [...document.querySelectorAll("#numbers tbody tr")]
                .map((r) => [...r.cells].map((c) => c.textContent)),
              flags: [...document.querySelectorAll("#flags b")].map((b) => b.textContent),
              tags: [...document.querySelectorAll("#tags span")].map((b) => b.textContent),
              command: command.split("\\n")[0].slice(2), printed: command.slice(command.indexOf("\\n") + 1),
              failed: !document.querySelector("#failure").hidden,
              reading: document.querySelector("#reading").textContent,
            };""")

    def geometry(self) -> dict:
        """Where the drawing is, in pixels of the photo file, and how far it lies from the photo on the screen."""
        return self.js("""
            const drawing = document.querySelector("#drawing"), picture = document.querySelector("#picture");
            const points = (name) => [...drawing.querySelectorAll(name)].map((path) =>
              path.getAttribute("d").match(/-?[\\d.]+/g).map(Number)).map((n) => [[n[0], n[1]], [n.at(-2), n.at(-1)]]);
            const seen = picture.getBoundingClientRect(), drawn = drawing.getScreenCTM();
            const [w, h] = SIZE;
            const off = [[0, 0], [w - 1, h - 1]].map(([x, y]) => [
              drawn.a * x + drawn.e - (seen.x + (x + 0.5) * seen.width / w),
              drawn.d * y + drawn.f - (seen.y + (y + 0.5) * seen.height / h)]);
            return { contacts: [...drawing.querySelectorAll(".point + .point")]
                       .map((path) => path.getAttribute("d").match(/-?[\\d.]+/g).slice(0, 2).map(Number)),
                     baseline: points(".baseline"), tangents: points(".tangent"),
                     off: Math.max(...off.flat().map(Math.abs)) };""".replace("SIZE", json.dumps(self.photo_size)))

    def misplaced_labels(self) -> list[str]:
        """Labels on the photo that its border cuts off or another label covers."""
        return self.js("""
            const box = document.querySelector("#photo").getBoundingClientRect();
            const tags = [...document.querySelectorAll("#tags span")]
              .map((e) => [e.textContent, e.getBoundingClientRect()]);
            const cut = (r) => r.left < box.left || r.right > box.right || r.top < box.top || r.bottom > box.bottom;
            const meet = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
            return tags.filter(([, r], i) => cut(r) || tags.some(([, other], k) => k !== i && meet(r, other)))
              .map(([text]) => text);""")

    def saved_csv(self) -> str:
        """The file that the button for the table saves."""
        return self.js("""
            const make = URL.createObjectURL;
            let blob;
            URL.createObjectURL = (b) => { blob = b; return make(b); };
            HTMLAnchorElement.prototype.click = () => {};
            document.querySelector("#save-csv").click();
            URL.createObjectURL = make;
            delete HTMLAnchorElement.prototype.click;
            return new TextDecoder("utf-8", { ignoreBOM: true }).decode(await blob.arrayBuffer());""")

    def picture(self) -> bytes:
        return base64.b64decode(self.call("Page.captureScreenshot", format="png")["data"])

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.call("Browser.close")
        self.ws.close()
        self.process.wait(timeout=20)


def wait(ready: Callable, what: str, seconds: float = 60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with contextlib.suppress(OSError):
            if value := ready():
                return value
        time.sleep(0.05)
    raise TimeoutError(f"waited {seconds:g} s for {what}")


def upright_size(path: Path) -> tuple[int, int] | None:
    """The size of a photo as it is shown, or None for a file that is none."""
    try:
        with Image.open(path) as im:
            return ImageOps.exif_transpose(im).size
    except OSError:
        return None


def command_line(command: str, folder: Path) -> tuple[str, str]:
    """What the command that the page shows prints on this computer, and the CSV it writes with --out."""
    with tempfile.TemporaryDirectory() as tmp:
        table = Path(tmp) / "results.csv"
        argv = [sys.executable, "-m", "dropangle", *shlex.split(command)[1:], "--out", str(table)]
        env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONIOENCODING": "utf-8"}
        printed = subprocess.run(argv, cwd=folder, env=env, capture_output=True, encoding="utf-8", timeout=300).stdout
        return printed.replace(f"; results in {table}", ""), table.read_bytes().decode("utf-8")


def same_csv(a: str, b: str) -> bool:
    """Whether two results files agree: the same text, and numbers within 0.0001, as the browser runs another
    build of the numerical libraries than this computer."""
    def number(cell: str) -> float | None:
        try:
            return float(cell)
        except ValueError:
            return None

    rows = [list(csv.reader(io.StringIO(text, newline=""))) for text in (a, b)]
    if [len(row) for row in rows[0]] != [len(row) for row in rows[1]]:
        return False
    return all(x == y or number(x) is not None and number(y) is not None and abs(number(x) - number(y)) < 1e-4
               for left, right in zip(*rows, strict=True) for x, y in zip(left, right, strict=True))


def check(ok: bool, what: str) -> None:
    print(("ok      " if ok else "FAILED  ") + what, flush=True)
    check.failed += not ok


check.failed = 0


def same_table(ours: str, theirs: str) -> bool:
    """Whether two printed tables agree: the same words, and numbers at most 1 apart in the last digit. That happens
    where the value lies on a rounding boundary; same_csv holds the values themselves to 0.0001."""
    def near(a: str, b: str) -> bool:
        decimals = [re.fullmatch(r"-?\d+\.(\d+)", word) for word in (a, b)]
        return a == b or (all(decimals) and len(decimals[0][1]) == len(decimals[1][1])
                          and abs(float(a) - float(b)) < 1.5 * 10 ** -len(decimals[0][1]))

    lines = [text.splitlines() for text in (ours, theirs)]
    return len(lines[0]) == len(lines[1]) and all(
        len(a.split()) == len(b.split()) and all(map(near, a.split(), b.split())) for a, b in zip(*lines, strict=True))


def same_as_command(page: Page, folder: Path, what: str) -> dict:
    """Check the page against the command it shows, run on this computer: output, cells, headline, flags, drawing
    and CSV."""
    shown = page.result()
    printed, table = command_line(shown["command"], folder)
    check(same_table(shown["printed"], printed), f"{what}: the page shows what the command prints: {shown['command']}"
                                                 f"{'' if shown['printed'] == printed else ' (one number rounded)'}")
    check(same_csv(page.saved_csv(), table), f"{what}: the table it saves is the command's CSV")
    rows = [row for row in csv.DictReader(io.StringIO(table.removeprefix("\ufeff"), newline="")) if not row["error"]]
    name = shlex.split(shown["command"])[2].removeprefix("./")
    lines = [line for line in shown["printed"].splitlines()[1:] if line.startswith(name) and "failed:" not in line]
    numbers = [line.removeprefix(name).split()[line.startswith(f"{name}#"):] for line in lines]
    cells = [[w for c in row for w in c.replace("°", "").replace("±", "").split()
              if w not in ("mm", "µL") and w[0] != "#"] for row in shown["cells"]]
    check(len(cells) == len(rows) and all(line[:len(row)] == row for line, row in zip(numbers, cells, strict=True)),
          f"{what}: its cells are those numbers: {' | '.join(', '.join(row) for row in cells)}")
    flags = {flag.split(":")[-1] for row in rows for flag in row["flags"].split(";") if flag}
    warned = bool(flags - INFORMATIONAL_FLAGS) or "failed:" in printed
    red = page.js("return document.querySelectorAll('#flags .warning').length > 0")
    check(all(any(flag in title for title in shown["flags"]) for flag in flags) and red == warned,
          f"{what}: every flag is shown: {', '.join(shown['flags']) or 'none'}")
    if name not in {photo for _, photo, _ in build.SAMPLES}:
        confident = "no reason to doubt" in shown["reading"] or "Check for each one" in shown["reading"]
        check(confident != warned, f"{what}: the headline fits the warnings: {shown['reading']!r}")
    drawn_where_measured(page, rows, what)
    return shown


def drawn_where_measured(page: Page, rows: list[dict], what: str) -> None:
    """The drawing lies on the photo, its contact points are those of the CSV, and its tangents have the angles."""
    drawn = page.geometry()
    contacts = [[float(row[f"{side}_contact_{xy}"]) for xy in "xy"] for row in rows for side in ("left", "right")]
    contacts = [c for c in contacts if not np.isnan(c).any()]
    angles = [float(row[f"{side}_deg"]) for row in rows for side in ("left", "right")]
    tangents_of = np.reshape(drawn["tangents"], (len(rows), -1, 2, 2))
    seen = []
    for (left, right), tangents in zip(drawn["baseline"], tangents_of, strict=True):
        along = np.subtract(right, left)
        for (low, high), inward in zip(tangents, (1, -1), strict=False):
            up = np.subtract(high, low)
            seen.append(np.degrees(np.arccos(inward * along @ up / np.hypot(*along) / np.hypot(*up))))
    check(drawn["off"] < 0.6 and np.allclose(drawn["contacts"], contacts, atol=0.02)
          and np.allclose(seen, angles, atol=0.1),
          f"{what}: drawn on the photo where it was measured, {drawn['off']:.2f} px off")


def check_numbers(page: Page, url: str, tmp: Path) -> None:
    """The examples and a photo of one's own, with every setting."""
    page.size(1280, 1000)
    check(not any(PYTHON_FILES in r["url"] for r in page.requests),
          "the first example is shown before Python is loaded")
    for name, photo, _ in build.SAMPLES:
        page.example(name)
        ready = same_as_command(page, build.PHOTOS, f"example {name}")
        said = page.js("document.querySelector('#run').click(); return document.querySelector('#status').textContent")
        page.wait_for_result()
        now = page.result()
        check({**now, "reading": ""} == {**ready, "reading": ""},
              f"example {name}: Python in the browser gives the same, {photo}")
        if megabytes := re.search(r"(\d+) MB", said):
            loaded = page.received / 1e6
            check(abs(loaded - float(megabytes[1])) < 3, f"it says {said!r} and has loaded {loaded:.1f} MB")
    warned = page.result()["flags"]
    page.fill(size_kind="--volume-ul", size=4)
    page.measure()
    shown = same_as_command(page, build.PHOTOS, "example gravity, with its volume")
    check("gravity_uncertain, left side" in warned and not shown["flags"],
          "example gravity: with the volume of 4 µL the warning is gone, as its text says")
    page.click("#run")
    page.fill(size=2)
    page.wait_until_idle()
    check("new settings" in page.text("#status"), f"a volume changed while measuring: {page.text('#status')!r}")
    page.example("clean")

    page.choose_file(OWN)
    check(page.js("return document.querySelector('#size-kind').value === ''"),
          "own photo: no volume is left over from the example")
    same_as_command(page, OWN.parent, "own photo")
    for what, values in (("a volume", {"size_kind": "--volume-ul", "size": 4}),
                         ("a scale and another liquid", {"size_kind": "--scale", "size": 170, "liquid": "glycerol"}),
                         ("a liquid by its density", {"liquid": "other", "density": 1100, "tension": 60})):
        page.fill(**values)
        page.measure()
        same_as_command(page, OWN.parent, f"own photo, {what}")


def check_files(page: Page, url: str, tmp: Path) -> None:
    """Other types of file, a photo with two drops, and files and photos that cannot be measured."""
    photo = Image.open(OWN)
    turned = photo.convert("RGB").transpose(Image.Transpose.ROTATE_90)
    exif = turned.getexif()
    exif[0x0112] = 6  # stored turned, shown upright
    turned.save(tmp / "turned.jpg", quality=95, exif=exif)
    Image.fromarray(np.asarray(photo).astype(np.uint16) * 257).save(tmp / "水滴 1.tif")
    twelve_bit = tmp / 'a "12-bit" $photo.png'
    Image.fromarray(np.asarray(photo).astype(np.uint16) * 16).save(twelve_bit)
    dense = Image.Exif()
    dense.update({0x011A: 144.0, 0x011B: 144.0, 0x0128: 2})
    dense.get_ifd(0x8769).update({0xA002: 640, 0xA003: 480})  # by which Chrome shows the photo at half its size
    photo.save(tmp / "dense.jpg", quality=95, exif=dense)
    for path in (tmp / "turned.jpg", tmp / "水滴 1.tif", twelve_bit, tmp / "dense.jpg"):
        page.choose_file(path)
        same_as_command(page, tmp, path.name)
        page.click("[data-view=whole]")
        ratio = page.js("return Number(document.querySelector('#photo').style.getPropertyValue('--ratio'))")
        seen, bright = page.js("""
            const image = document.querySelector("#picture"), canvas = new OffscreenCanvas(64, 48);
            const pen = canvas.getContext("2d");
            pen.drawImage(image, 0, 0, 64, 48);
            return [image.naturalWidth / image.naturalHeight, pen.getImageData(32, 4, 1, 1).data[0]];""")
        check(abs(ratio - 4 / 3) < 0.01 and abs(seen - 4 / 3) < 0.01 and bright > 200,
              f"{path.name}: shown upright, whole and bright")

    page.choose_file(TWO_DROPS)
    check(page.result()["failed"] and "Several drops" in page.text("#what-to-do"),
          f"two drops: {page.text('#failure')!r}")
    page.fill(several=True)
    page.measure()
    shown = same_as_command(page, TWO_DROPS.parent, "two drops, each measured")
    check(len(shown["cells"]) == 2 and len(shown["tags"]) == 2, "two drops: a row and a label for each")
    page.fill(size_kind="--volume-ul", size=8)
    page.measure()
    same_as_command(page, TWO_DROPS.parent, "two drops of different size, said to have the same volume")
    Image.open(TWO_DROPS).crop((200, 0, 1280, 950)).save(tmp / "one cut.png")
    page.fill(size_kind="")
    page.choose_file(tmp / "one cut.png")
    same_as_command(page, tmp, "two drops, one cut by the border")
    page.fill(several=False)

    page.drop(tmp)
    page.wait_until_idle()
    check("not a folder" in page.text("#status"), f"a folder: {page.text('#status')!r}")
    page.choose_file(OWN)

    (tmp / "notes.png").write_text("this is no picture")
    (tmp / "IMG_0001.HEIC").write_bytes(b"\0\0\0\x18ftypheic")
    photo.crop((0, 300, 700, 960)).save(tmp / "cut.png")
    photo.crop((0, 0, 1280, 300)).save(tmp / "empty.png")
    Image.fromarray(255 - np.asarray(photo)).save(tmp / "light.png")
    photo.resize((60, 45)).save(tmp / "small.png")
    for name, part in (("notes.png", "cannot read"), ("IMG_0001.HEIC", "HEIC"), ("cut.png", "border of the photo"),
                       ("empty.png", "found no drop"), ("light.png", "from behind"), ("small.png", "too small")):
        page.choose_file(tmp / name)
        told = page.text("#failure")
        check(page.result()["failed"] and part in told.split("\n")[0] and "Traceback" not in told
              and page.js("return ['.local', '#numbers'].every((e) => document.querySelector(e).hidden)"),
              f"{name}: {told!r}")
        page.click("#lang")
        told = page.text("#what-to-do")
        check(any("\u4e00" <= c <= "\u9fff" for c in told), f"{name}, in Chinese: {told}")
        page.click("#lang")


def check_layout(page: Page, url: str, tmp: Path) -> None:
    """The page on a computer, a tablet and a phone, light and dark, in both languages."""
    for width, dark in ((1280, False), (768, True), (375, False), (375, True)):
        page.size(width, 800, dark)
        for lang in ("en", "zh"):
            page.open(f"{url}?lang={lang}")
            wrong = []
            for name, _, _ in build.SAMPLES:
                page.example(name)
                wrong += page.js("""
                    const root = document.documentElement;
                    return [
                      ...(root.scrollWidth > root.clientWidth ? [`wider than the screen: ${root.scrollWidth} px`] : []),
                      ...[...document.querySelectorAll("[data-t], #flags li, option")]
                        .filter((e) => !e.textContent.trim() || e.textContent.includes("undefined"))
                        .map((e) => e.outerHTML),
                    ];""") + page.misplaced_labels()
            check(not wrong, f"{width} px, {'dark' if dark else 'light'}, {lang}: everything fits, no text missing "
                             f"{wrong or ''}")

    page.size(375, 667)
    page.open(f"{url}?lang=en")
    page.example("edge")
    top, bottom = page.js("const r = document.querySelector('#photo').getBoundingClientRect();"
                          "return [r.top, r.bottom]")
    check(top >= 0 and bottom <= 667, f"on a phone, an example is on the screen: {top:.0f} to {bottom:.0f} px")
    drops = {"flat": synth.Scene(angle_deg=30, width_px=120), "tall": synth.Scene(angle_deg=160, width_px=300),
             "beside the border": synth.Scene(angle_deg=80, axis_x_offset_px=-215, width_px=300),
             "low in the photo": synth.Scene(angle_deg=80, width_px=300, contact_y_frac=0.955)}
    for name, scene in drops.items():
        Image.fromarray(synth.render(replace(scene, blur_px=1, noise=0.01))[0]).save(tmp / f"{name}.png")
    for path in (*(tmp / f"{name}.png" for name in drops), TWO_DROPS):
        page.choose_file(path)
        if path == TWO_DROPS:
            page.fill(several=True)
            page.measure()
        labels, wrong = page.result()["tags"], page.misplaced_labels()
        check(len(labels) == 2 and not wrong,
              f"on a phone, {path.stem}: both labels are readable, {labels} {wrong or ''}")


def check_traffic(page: Page, url: str, tmp: Path) -> None:
    """What the page and its worker asked the network for: nothing but the files of the site and of Python, each by
    its plain address, so that no part of a photo can be in one."""
    site = {"", "?lang=en", "?lang=zh", "worker.js", "dropangle.zip", "data.json", *build.PAGE,
            *(f"photos/{photo}" for _, photo, _ in build.SAMPLES)}
    with urllib.request.urlopen(f"{PYTHON_FILES}pyodide-lock.json", timeout=60) as answer:
        wheels = {package["file_name"] for package in json.load(answer)["packages"].values()}
    allowed = {f"{url}{path}" for path in site} | {f"{PYTHON_FILES}{name}" for name in PYODIDE | wheels}
    strange = [f"{r['method']} {r['url'][:200]}" for r in page.requests
               if not (r["method"] == "GET" and not r.get("hasPostData")
                       and (r["url"] in allowed or r["url"].startswith(("blob:", "data:"))))]
    check(not strange, f"{len(page.requests)} requests, all for the files of the site or of Python; no photo is sent "
                       f"{strange or ''}")
    check(not page.problems, f"no errors in the console {page.problems or ''}")


@contextlib.contextmanager
def served(site: Path) -> Iterator[str]:
    """The address at which this computer serves the folder."""
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *_: object) -> None:
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=site))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()


def record(page: Page, url: str, gif: Path | None, png: Path | None) -> None:
    """A short film of the page: the three examples, the volume that takes a warning away, a photo of one's own."""
    page.size(*FILM, scale=2)
    page.js("""
        document.querySelector("header").style.paddingTop = "10px";
        document.querySelector("h1").style.margin = "8px 0 4px";
        document.querySelector(".lead").style.display = "none";
        document.querySelector(".photos").style.marginTop = "14px";""")
    page.example("gravity")
    page.measure()  # so that Python is loaded, and the film shows how long measuring takes and no more
    page.example("clean")
    if png:
        picture = Image.open(io.BytesIO(page.picture())).convert("RGB")
        picture.quantize(256, dither=Image.Dither.NONE).save(png, optimize=True)
        print(f"wrote {png}, {png.stat().st_size / 1e6:.2f} MB")
    if not gif:
        return
    page.size(*FILM)
    page.js("""
        const hand = document.createElement("div");
        hand.id = "hand";
        hand.style = "position:fixed;left:560px;top:420px;width:22px;height:22px;margin:-11px;border-radius:50%;"
          + "background:rgba(25,25,25,.45);border:2px solid #fff;box-shadow:0 0 0 1px rgba(0,0,0,.4);z-index:9;"
          + "pointer-events:none";
        document.body.append(hand);""")
    frames: list[tuple[Image.Image, int]] = []
    hand = [560.0, 420.0]

    def shot(ms: int) -> None:
        frames.append((Image.open(io.BytesIO(page.picture())).convert("RGB"), ms))

    def to(selector: str, steps: int = 6) -> None:
        x, y = page.js(f"const r = document.querySelector({json.dumps(selector)}).getBoundingClientRect();"
                       "return [r.x + Math.min(r.width / 2, 130), r.y + r.height / 2]")
        x0, y0 = hand
        for k in range(1, steps + 1):
            hand[:] = [x0 + (x - x0) * k / steps, y0 + (y - y0) * k / steps]
            page.js(f"Object.assign(document.getElementById('hand').style, "
                    f"{{ left: '{hand[0]}px', top: '{hand[1]}px' }})")
            shot(60)

    shot(2600)
    to("[data-sample=edge]")
    page.example("edge")
    shot(2600)
    to("[data-view=right]")
    page.click("[data-view=right]")
    shot(2400)
    to("[data-sample=gravity]")
    page.example("gravity")
    shot(2800)
    to("#size-kind")
    page.fill(size_kind="--volume-ul")
    shot(700)
    page.fill(size=4)
    shot(700)
    to("#run")
    page.click("#run")
    shot(900)
    page.wait_for_result()
    shot(2800)
    to("#drop")
    page.js("document.querySelector('#drop').classList.add('over')")
    shot(500)
    page.js("document.querySelector('#drop').classList.remove('over')")
    page.choose_file(OWN)
    shot(3600)

    images = [im for im, _ in frames]
    chosen = [images[i] for i in (0, len(images) // 3, len(images) // 2, -1)]
    sample = Image.new("RGB", (FILM[0], FILM[1] * len(chosen) + 100 * len(FILM_COLOURS)))
    for k, im in enumerate(chosen):
        sample.paste(im, (0, k * FILM[1]))
    for k, colour in enumerate(FILM_COLOURS):
        sample.paste(colour, (0, FILM[1] * len(chosen) + 100 * k, FILM[0], FILM[1] * len(chosen) + 100 * (k + 1)))
    palette = sample.quantize(160, method=Image.Quantize.MEDIANCUT)
    paletted = [im.quantize(palette=palette, dither=Image.Dither.NONE) for im in images]
    paletted[0].save(gif, save_all=True, append_images=paletted[1:], duration=[ms for _, ms in frames], loop=0,
                     optimize=True)
    print(f"wrote {gif}, {gif.stat().st_size / 1e6:.2f} MB, {sum(ms for _, ms in frames) / 1000:.1f} s")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gif", type=Path, help="record a short film of the page here, instead of checking it")
    parser.add_argument("--png", type=Path, help="save a picture of the page here, instead of checking it")
    parser.add_argument("--lang", choices=("en", "zh"), default="en", help="language of the film and the picture")
    args = parser.parse_args()
    filming = args.gif or args.png
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        build.build(Path(tmp) / "site")
        with served(Path(tmp) / "site") as url, ThreadPoolExecutor() as pool:
            def run(part: Callable[[Page, str, Path], None]) -> None:
                photos = Path(tmp) / part.__name__
                photos.mkdir()
                page = Page(f"{url}?lang={args.lang if filming else 'en'}", str(Path(tmp) / f"profile {part.__name__}"))
                try:
                    part(page, url, photos)
                    if not filming:
                        check_traffic(page, url, photos)
                finally:
                    page.close()

            def film(page: Page, url: str, _: Path) -> None:
                record(page, url, args.gif, args.png)

            for _ in pool.map(run, (film,) if filming else (check_numbers, check_files, check_layout)):
                pass
    if not filming:
        print("all checks passed" if not check.failed else f"{check.failed} checks FAILED")
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
