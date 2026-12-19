"""Build a single-file Python launcher plus a synthetic demo and editable project."""

import shutil
import sys
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from musedashcustom.album import Project
    from musedashcustom.chart import LEVELS, arrange
    from musedashcustom.demo import synthesize
    from musedashcustom.session import save_session, FEATURES

    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "app"
        shutil.copytree(
            ROOT / "musedashcustom",
            stage / "musedashcustom",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        shutil.copyfile(ROOT / "launch.py", stage / "__main__.py")
        zipapp.create_archive(
            stage,
            out / "MuseDashCustom.pyz",
            interpreter="/usr/bin/env python3",
            compressed=True,
        )
        synthesize(out / "Orbit.wav")
        project = Project(out / "Orbit.wav", tmp)
        cfg = project.settings
        cfg.author = "MuseDashCustom"
        cfg.keywords = "Orbit, Demo"
        cfg.features = tuple(FEATURES)
        cfg.style = "phrases"
        charts = {
            i: arrange(
                project.events,
                project.duration,
                i,
                style=cfg.style,
                features=cfg.features,
                spans=project.spans,
                bpm=cfg.bpm,
            )
            for i in LEVELS
        }
        save_session(out / "Orbit.mdc", project, cfg, charts)
        print(
            project.export(
                out / "Orbit.mdm", settings=cfg, charts=charts, overwrite=True
            )
        )


if __name__ == "__main__":
    main()
