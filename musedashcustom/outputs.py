"""Plan the entire queue once. Retries must use the same destinations."""

from collections import Counter
from pathlib import Path
from unicodedata import normalize


def _key(path):
    return normalize("NFC", str(path)).casefold()


def plan(files, folder=None):
    sources = [Path(f) for f in files]
    stems = Counter(_key(p.stem) for p in sources)
    occupied = {_key(p.absolute()) for p in sources}
    jobs = []
    for src in sources:
        name = src.name if stems[_key(src.stem)] > 1 else src.stem
        if src.suffix.casefold() == ".mdm":
            name += "-edit"
        dest = Path(folder) if folder else src.parent
        target = dest / (name + ".mdm")
        index = 2
        while _key(target.absolute()) in occupied:
            target = dest / f"{name}-{index}.mdm"
            index += 1
        occupied.add(_key(target.absolute()))
        jobs.append((src, target))
    return jobs
