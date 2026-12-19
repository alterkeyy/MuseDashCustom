"""Download exactly the two Linux packaging assets specified by this workflow."""

import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.request import urlopen

ASSETS = (
    ("appimagetool", "appimagetool-x86_64.AppImage"),
    ("type2-runtime", "runtime-x86_64"),
)


def checked_asset(repo, name, output):
    project = f"AppImage/{repo}"
    with urlopen(
        f"https://api.github.com/repos/{project}/releases/tags/continuous", timeout=30
    ) as f:
        assets = json.load(f)["assets"]
    matches = [asset for asset in assets if asset["name"] == name]
    if len(matches) != 1:
        raise ValueError(f"Expected one release asset for {project}/{name}")
    digest = matches[0].get("digest") or ""
    if not re.fullmatch("sha256:[0-9a-f]{64}", digest):
        raise ValueError(f"Missing GitHub SHA-256 for {name}")
    url = f"https://github.com/{project}/releases/download/continuous/{name}"
    hasher = hashlib.sha256()
    with urlopen(url, timeout=90) as src, output.open("xb") as dst:
        while chunk := src.read(256 * 1024):
            hasher.update(chunk)
            dst.write(chunk)
    if digest != "sha256:" + hasher.hexdigest():
        output.unlink()
        raise ValueError(f"Checksum mismatch for {name}")
    print(name, digest)


if __name__ == "__main__":
    directory = Path(sys.argv[1])
    for repo, name in ASSETS:
        checked_asset(repo, name, directory / name)
