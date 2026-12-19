"""Stage a Python launcher and synthetic example without clobbering a user's files."""

import argparse
import os
import shutil
import sys
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PRODUCTS = (
    "MuseDashCustom.pyz",
    "Orbit.wav",
    "Orbit.mdc",
    "Orbit.mdm",
    "Orbit-guide-3.ogg",
    "Studio-Sessions.mdp",
)


def build(folder):
    from examples import aurora
    from musedashcustom.album import Project
    from musedashcustom.packs import create_pack
    from musedashcustom.timing import BeatGrid
    from musedashcustom.chart import LEVELS
    from musedashcustom.demo import synthesize
    from musedashcustom.guide import export_guide
    from musedashcustom.session import FEATURES, save_session

    stage = folder / "app"
    package = stage / "musedashcustom"
    package.mkdir(parents=True)
    for module in (ROOT / "musedashcustom").glob("*.py"):
        shutil.copyfile(module, package / module.name)
    shutil.copyfile(ROOT / "launch.py", stage / "__main__.py")
    zipapp.create_archive(
        stage, folder / PRODUCTS[0], interpreter="/usr/bin/env python3", compressed=True
    )
    synthesize(folder / "Orbit.wav")
    project = Project(folder / "Orbit.wav", folder)
    cfg = project.settings
    cfg.author = "MuseDashCustom"
    cfg.keywords = "Orbit, Demo"
    cfg.features = tuple(FEATURES)
    cfg.style = "phrases"
    charts = {i: project.compose(cfg, i) for i in LEVELS}
    save_session(folder / "Orbit.mdc", project, cfg, charts)
    export_guide(project, folder / "Orbit-guide-3.ogg", cfg, charts, 3)
    counts = project.export(folder / "Orbit.mdm", settings=cfg, charts=charts)
    other = folder / "aurora"
    other.mkdir()
    aurora.synthesize(other / "Aurora.wav")
    bridge = Project(other / "Aurora.wav", other)
    bridge.grids = {i: BeatGrid(aurora.BPM, aurora.CHANGES) for i in LEVELS}
    config = bridge.settings
    config.bpm = aurora.BPM
    config.variable = True
    config.author = "MuseDashCustom"
    config.features = tuple(FEATURES)
    config.scene = "scene_02"
    config.style = "alternate"
    bridge.export(other / "Aurora.mdm", settings=config)
    create_pack(
        [folder / "Orbit.mdm", other / "Aurora.mdm"],
        folder / "Studio-Sessions.mdp",
        "Studio Sessions",
    )
    return counts


def publish(out, force=False):
    out.mkdir(parents=True, exist_ok=True)
    collisions = [name for name in PRODUCTS if os.path.lexists(out / name)]
    if collisions and not force:
        raise FileExistsError(
            "输出已存在，请更换 --output 或确认后加 --force · " + ", ".join(collisions)
        )
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        stage = Path(tmp)
        counts = build(stage)
        for name in PRODUCTS:
            source = stage / name
            target = out / name
            if force:
                os.replace(source, target)
            else:
                with source.open("rb") as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
                shutil.copymode(source, target)
        return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path, default=ROOT / "dist")
    parser.add_argument("--force", action="store_true", help="允许覆盖已有启动包和示例")
    args = parser.parse_args()
    try:
        print(publish(args.output, args.force))
    except FileExistsError as exc:
        parser.error(str(exc))
