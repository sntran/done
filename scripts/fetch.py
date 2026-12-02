#!/usr/bin/env python3
"""Fetch the pinned Deno source, checking its digest before safe extraction."""

import hashlib
import json
from pathlib import Path
import shutil
import tarfile
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parent.parent


def fetch():
    pin = json.loads((ROOT / "upstream.json").read_text())["deno"]
    downloads = ROOT / "build" / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    archive = downloads / f"deno-{pin['commit'][:8]}.tar.gz"
    if not archive.exists():
        with tempfile.NamedTemporaryFile(dir=downloads, delete=False) as out:
            partial = Path(out.name)
            try:
                with urllib.request.urlopen(pin["url"], timeout=60) as response:
                    shutil.copyfileobj(response, out)
            except BaseException:
                partial.unlink(missing_ok=True)
                raise
        with partial.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256").hexdigest()
        if digest != pin["sha256"]:
            partial.unlink()
            raise SystemExit("Downloaded Deno source has the wrong SHA-256")
        partial.replace(archive)
    with archive.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    if digest != pin["sha256"]:
        raise SystemExit(f"SHA-256 mismatch: remove {archive} and retry")
    upstream = ROOT / "build" / "upstream"
    upstream.mkdir(parents=True, exist_ok=True)
    destination = upstream / f"deno-{pin['commit']}"
    # Keep subsequent local porting changes; never overwrite an existing tree.
    if destination.exists():
        print(f"Source already exists (preserved without revalidation): {destination}")
        return
    with tempfile.TemporaryDirectory(dir=upstream) as temporary:
        with tarfile.open(archive) as source:
            source.extractall(temporary, filter="data")
        (Path(temporary) / destination.name).rename(destination)
    print(destination)


if __name__ == "__main__":
    fetch()
