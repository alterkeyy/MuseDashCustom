"""Qt thread boundaries for conversion. Worker methods never touch widgets."""

import tempfile
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .album import Project
from .artwork import attachment, picture, replace_cover
from .audio import render_preview
from .doctor import audio_status
from .guide import export_guide
from .tasks import checkpoint, controlled, explain


def workspace():
    return tempfile.TemporaryDirectory(ignore_cleanup_errors=True)


class MediaWorker(QThread):
    progress = Signal(str)

    def __init__(self):
        super().__init__()
        self.error = ""

    def run(self):
        try:
            with controlled(self.isInterruptionRequested, self.progress.emit):
                self.process()
        except Exception as exc:
            self.error = explain(exc)

    def process(self):
        raise NotImplementedError


class Loader(MediaWorker):
    def __init__(
        self, file, stem, device, manual_bpm, track=1, window=None, member=None
    ):
        super().__init__()
        self.file = file
        self.member = member
        self.input_track = track
        self.window = window
        self.manual_bpm = manual_bpm
        self.stem, self.device = stem, device
        self.tmp = None
        self.project = None

    def process(self):
        self.tmp = workspace()
        source = self.file
        if self.member:
            from .packs import extract_member

            checkpoint("正在读取曲包中的单曲…")
            source = Path(self.tmp.name) / "selected.mdm"
            extract_member(self.file, self.member, source)
        self.project = Project(
            source,
            self.tmp.name,
            stem=self.stem,
            device=self.device,
            manual_bpm=self.manual_bpm,
            track=self.input_track,
            window=self.window,
        )
        if self.member:
            self.project.pack_origin = (Path(self.file), self.member)
        checkpoint()


class Exporter(MediaWorker):
    def __init__(self, project, path, settings, charts, expected, guide_level=None):
        super().__init__()
        self.project = project
        self.path = path
        self.settings = settings
        self.charts = charts
        self.expected = expected
        self.guide_level = guide_level

    def process(self):
        if self.guide_level is not None:
            export_guide(
                self.project,
                self.path,
                self.settings,
                self.charts,
                self.guide_level,
                overwrite=self.expected is not None,
                expected=self.expected,
            )
            return
        self.project.export(
            self.path,
            settings=self.settings,
            charts=self.charts,
            overwrite=self.expected is not None,
            expected=self.expected,
        )


class CoverChange(MediaWorker):
    def __init__(self, project, path):
        super().__init__()
        self.project = project
        self.path = path

    def process(self):
        checkpoint("正在处理封面…")
        if self.path == "embedded":
            data = attachment(self.project.source, self.project.cover_index)
        elif self.path == "wave":
            data = self.project.wave_cover
        else:
            data = picture(self.path)
        replace_cover(self.project.folder, data)


class AudioProbe(MediaWorker):
    def __init__(self, preview=None):
        super().__init__()
        self.preview = preview

    def process(self):
        available, detail = audio_status()
        if not available:
            raise RuntimeError(detail)
        checkpoint()


class Preview(MediaWorker):
    def __init__(self, project, settings):
        super().__init__()
        self.project = project
        self.settings = settings
        self.file = project.folder / "listen.ogg"

    def process(self):
        with tempfile.TemporaryDirectory(dir=self.project.folder) as tmp:
            demo = render_preview(
                self.project.folder, Path(tmp), self.settings, self.project.duration
            )
            checkpoint()
            demo.replace(self.file)
