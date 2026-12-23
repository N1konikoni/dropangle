"""Download the public datasets listed in datasets.toml and unpack them for run.py.

    python benchmark/public/fetch.py                     every dataset that can be downloaded
    python benchmark/public/fetch.py sorec haze          only these
    python benchmark/public/fetch.py --from-zip FILE     import an archive downloaded in a browser
    python benchmark/public/fetch.py --data DIR          another cache folder

Zenodo files are downloaded and kept only if their SHA-256 and md5 match datasets.toml.
Mendeley Data refuses automated downloads, so those archives are downloaded by hand ("Download
All" on the record page) and imported with --from-zip, which accepts a file whose SHA-256
matches, or whose member files match (content_sha256), so a repacked archive is accepted too.
Each dataset is unpacked into DIR/<dataset>/, archives inside archives included, keeping image,
table and text files only and dropping a single top-level folder; whatever else was in that
folder, apart from the archives, is removed first. Nothing downloaded is executed. Reruns skip
datasets already in place; delete a dataset's folder to fetch it afresh.
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import io
import os
import shutil
import sys
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
DATASETS = HERE / "datasets.toml"
DATA = HERE / "data"
DATA_SUFFIXES = frozenset({".png", ".bmp", ".jpg", ".jpeg", ".tif", ".tiff", ".csv", ".json", ".xlsx", ".txt", ".md"})
STAMP = ".fetched"
CHUNK = 1 << 20
TIMEOUT_S = 60


@dataclass(frozen=True)
class RemoteFile:
    """One file of a dataset's record. url is None for files that must be downloaded by hand."""

    dataset: str
    name: str
    url: str | None
    sha256: str
    md5: str | None
    content_sha256: str | None
    size: int


class FetchError(RuntimeError):
    """A file could not be downloaded, verified or unpacked."""


def load(path: Path = DATASETS) -> dict[str, dict]:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def remote_files(catalog: dict[str, dict], dataset: str) -> list[RemoteFile]:
    return [RemoteFile(dataset, f["name"], f.get("url"), f["sha256"], f.get("md5"), f.get("content_sha256"),
                       f["bytes"]) for f in catalog[dataset]["files"]]


def _signature(files: list[RemoteFile]) -> str:
    return "\n".join(f.sha256 for f in files)


def ready(cache: Path, catalog: dict[str, dict], dataset: str) -> bool:
    """True when the dataset's files, as datasets.toml lists them now, are verified and unpacked
    into cache/dataset."""
    stamp = cache / dataset / STAMP
    return stamp.is_file() and stamp.read_text().strip() == _signature(remote_files(catalog, dataset))


def digests(path: Path) -> tuple[str, str]:
    """(sha256, md5) of a file."""
    sha, md5 = hashlib.sha256(), hashlib.md5()
    with open(path, "rb") as fh:
        while chunk := fh.read(CHUNK):
            sha.update(chunk)
            md5.update(chunk)
    return sha.hexdigest(), md5.hexdigest()


def _members(archive: zipfile.ZipFile) -> tuple[list[zipfile.ZipInfo], int]:
    """The data files and inner archives of an archive, and how many leading folders to drop
    (1 when they all sit in one top-level folder)."""
    keep = []
    for info in archive.infolist():
        path = PurePosixPath(info.filename)
        if info.filename.startswith("/") or any(ch in info.filename for ch in "\\:") or ".." in path.parts:
            raise FetchError(f"unsafe path in archive: {info.filename!r}")
        hidden = path.parts[0] == "__MACOSX" or any(p.startswith(".") for p in path.parts)
        if not info.is_dir() and not hidden and path.suffix.lower() in DATA_SUFFIXES | {".zip"}:
            keep.append(info)
    parts = [PurePosixPath(i.filename).parts for i in keep]
    single_top = len({p[0] for p in parts}) == 1 and all(len(p) > 1 for p in parts)
    return keep, int(single_top)


def content_digest(archive: zipfile.ZipFile) -> str:
    """SHA-256 over the sorted lines "path<TAB>sha256 of the member" of the archive's data files
    and inner archives; it does not change when the same files are zipped again."""
    members, drop = _members(archive)
    lines = sorted(f"{'/'.join(PurePosixPath(i.filename).parts[drop:])}\t"
                   f"{hashlib.sha256(archive.read(i)).hexdigest()}\n" for i in members)
    return hashlib.sha256("".join(lines).encode()).hexdigest()


def verify(f: RemoteFile, path: Path) -> str:
    """How path matches f; raises FetchError when it does not."""
    sha, md5 = digests(path)
    if sha == f.sha256 and f.md5 in (None, md5):
        return "checksum matches"
    if f.content_sha256 and zipfile.is_zipfile(path):
        try:
            with zipfile.ZipFile(path) as zf:
                if content_digest(zf) == f.content_sha256:
                    return "archive differs but every member file matches"
        except (zipfile.BadZipFile, zlib.error, EOFError):
            pass
    raise FetchError(f"{path.name}: checksum mismatch (sha256 {sha}, md5 {md5})")


def unpack(archive: zipfile.ZipFile, into: Path) -> int:
    """Write the archive's data files under into, inner archives into a folder named after
    them; returns the number of files written."""
    members, drop = _members(archive)
    count = 0
    for info in members:
        target = into.joinpath(*PurePosixPath(info.filename).parts[drop:])
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.suffix.lower() == ".zip":
            with zipfile.ZipFile(io.BytesIO(archive.read(info))) as inner:
                count += unpack(inner, target.with_suffix(""))
            continue
        with archive.open(info) as src, open(target, "wb") as dst:
            shutil.copyfileobj(src, dst, CHUNK)
        count += 1
    return count


def download(f: RemoteFile, target: Path) -> None:
    """Download f.url to target through a .part file; target appears only once verified."""
    part = target.with_name(target.name + ".part")
    print(f"  downloading {f.name} ({f.size / 1e6:.0f} MB) from {f.url}", flush=True)
    start = time.monotonic()
    request = urllib.request.Request(f.url, headers={"User-Agent": "dropangle-benchmark-fetch"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response, open(part, "wb") as out:
            shutil.copyfileobj(response, out, CHUNK)
        verify(f, part)
    except (OSError, http.client.HTTPException, FetchError) as exc:
        part.unlink(missing_ok=True)
        raise FetchError(f"{f.name}: download failed ({exc}); run fetch.py again") from None
    os.replace(part, target)
    print(f"  verified {f.name} in {time.monotonic() - start:.0f} s", flush=True)


def fetch_dataset(cache: Path, catalog: dict[str, dict], name: str) -> bool:
    """Make the dataset verified and unpacked in cache/name. Returns False, after printing how
    to get it, when a file that must be downloaded by hand is not there yet."""
    folder, files = cache / name, remote_files(catalog, name)
    if ready(cache, catalog, name):
        print("  ready")
        return True
    for f in files:
        target = folder / f.name
        if target.is_file():
            try:
                print(f"  {f.name}: {verify(f, target)}")
            except FetchError as exc:
                print(f"  {exc}; removed")
                target.unlink()
        if target.is_file():
            continue
        if f.url is None:
            print(f"  {f.name}: not here. Download it in a browser from {catalog[name]['record']} "
                  f"(\"Download All\"),\n  then run: python benchmark/public/fetch.py --from-zip PATH_TO_THE_ZIP")
            return False
        folder.mkdir(parents=True, exist_ok=True)
        download(f, target)
    archives = {f.name for f in files}
    for entry in folder.iterdir():
        if entry.name in archives:
            continue
        if entry.is_dir() and not entry.is_symlink():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    for f in files:
        if f.name.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(folder / f.name) as zf:
                    print(f"  unpacked {unpack(zf, folder)} files from {f.name}")
            except (zipfile.BadZipFile, zlib.error, EOFError) as exc:
                raise FetchError(f"{f.name}: cannot unpack ({exc}); delete {folder} and fetch again") from None
    (folder / STAMP).write_text(_signature(files) + "\n")
    return True


def import_archive(cache: Path, catalog: dict[str, dict], path: Path) -> str:
    """Copy a hand-downloaded file into the cache folder of the dataset whose file it matches;
    returns that dataset's name."""
    for name in catalog:
        for f in remote_files(catalog, name):
            try:
                how = verify(f, path)
            except FetchError:
                continue
            print(f"{path}: {name} / {f.name}, {how}")
            (cache / name).mkdir(parents=True, exist_ok=True)
            (cache / name / STAMP).unlink(missing_ok=True)
            shutil.copyfile(path, cache / name / f.name)
            return name
    raise FetchError(f"{path}: matches no file in {DATASETS.name}")


def main(argv: list[str] | None = None) -> int:
    catalog = load()
    parser = argparse.ArgumentParser(description="Download and verify the public contact-angle datasets.")
    parser.add_argument("datasets", nargs="*", metavar="dataset",
                        help=f"any of {', '.join(catalog)}; default all, or those given with --from-zip")
    parser.add_argument("--from-zip", type=Path, action="append", default=[], metavar="FILE",
                        help="import a file downloaded in a browser; may be given more than once")
    parser.add_argument("--data", type=Path, default=DATA, help=f"cache folder (default {DATA})")
    args = parser.parse_args(argv)
    unknown = sorted(set(args.datasets) - set(catalog))
    if unknown:
        parser.error(f"unknown dataset {', '.join(unknown)}; choose from {', '.join(catalog)}")
    imported = []
    for path in args.from_zip:
        try:
            imported.append(import_archive(args.data, catalog, path))
        except (FetchError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    asked = list(dict.fromkeys([*args.datasets, *imported]))
    missing = []
    for name in asked or list(catalog):
        print(f"{name}: {catalog[name]['doi']} ({catalog[name]['license']})")
        try:
            if not fetch_dataset(args.data, catalog, name) and name in asked:
                missing.append(name)
        except FetchError as exc:
            print(f"  error: {exc}", file=sys.stderr)
            missing.append(name)
    if missing:
        print(f"not fetched: {', '.join(missing)}", file=sys.stderr)
        return 1
    print(f"datasets in {args.data}: {', '.join(n for n in catalog if ready(args.data, catalog, n)) or 'none'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
