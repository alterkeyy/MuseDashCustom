import json
import zipfile

import pytest
from musedashcustom.album import Project
from musedashcustom.__main__ import main
from musedashcustom.demo import synthesize
from musedashcustom.packs import create_pack, inspect_pack, collect_albums, metadata
from musedashcustom.tasks import controlled, Cancelled


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    root = tmp_path_factory.mktemp("library")
    source = root / "original.wav"
    synthesize(source)
    project = Project(source, root)
    a, b = root / "甲.mdm", root / "Blue.MDM"
    project.export(a, levels=[1], title="A")
    project.export(b, levels=[2, 3], title="B")
    return a, b


def test_pack_preserves_order_inner_bytes_and_json(library, tmp_path, capsys):
    a, b = library
    path = tmp_path / "collect.mdp"
    result = create_pack([b, a], path, "我的曲包", color="#DAaa33", scroll=True)
    assert [x["file"] for x in result["albums"]] == ["Blue.mdm", "甲.mdm"]
    with zipfile.ZipFile(path) as z:
        assert z.namelist() == ["pack.json", "Blue.mdm", "甲.mdm"]
        assert z.read("Blue.mdm") == b.read_bytes()
        assert z.read("甲.mdm") == a.read_bytes()
        assert json.loads(z.read("pack.json")) == dict(
            title="我的曲包", titleColorHex="#DAaa33", longTextScroll=True
        )
    assert main(["check", str(path), "--deep", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert list(info["albums"][0]["charts"]) == ["2", "3"]
    assert list(info["albums"][1]["charts"]) == ["1"]


def test_pack_cli_folder(library, tmp_path, capsys):
    path = tmp_path / "demo.mdp"
    assert (
        main(
            [
                "pack",
                str(library[0].parent),
                "--title",
                "demo",
                "-o",
                str(path),
                "--json",
            ]
        )
        == 0
    )
    assert len(json.loads(capsys.readouterr().out)["albums"]) == 2
    assert main(["pack", str(library[0]), "--title", "new", "-o", str(path)]) == 1
    assert inspect_pack(path)["pack"]["title"] == "demo"


@pytest.mark.parametrize(
    "title,color",
    [("  ", "#000000"), ("abc", "green"), ("abc", None), ("a\nb", "#00ae23")],
)
def test_invalid_metadata(title, color):
    with pytest.raises(ValueError):
        metadata(title, color)


def test_collisions_and_bad_members(library, tmp_path):
    a, b = library
    with pytest.raises(ValueError, match="同名"):
        collect_albums([a, a])
    with pytest.raises(ValueError):
        collect_albums([])
    bad = tmp_path / "truncated.mdm"
    bad.write_bytes(b"bad")
    old = tmp_path / "keep.mdp"
    old.write_bytes(b"keep this")
    with pytest.raises(ValueError, match="第 2 首"):
        create_pack([a, bad], old, "x", overwrite=True)
    assert old.read_bytes() == b"keep this"
    with zipfile.ZipFile(tmp_path / "paths.mdp", "w") as z:
        z.writestr("pack.json", '{"title":"demo"}')
        z.write(b, "../escape.mdm")
    with pytest.raises(ValueError, match="根目录"):
        inspect_pack(tmp_path / "paths.mdp")


def test_cancel_mid_pack(library, tmp_path):
    updates = []
    path = tmp_path / "cancel.mdp"
    with pytest.raises(Cancelled), controlled(lambda: len(updates) > 1, updates.append):
        create_pack(library, path, "cancel")
    assert not path.exists()
    assert not list(tmp_path.iterdir())


def test_collection_editor_order_and_background_export(library, tmp_path, monkeypatch):
    import time
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from musedashcustom.gui import QApplication, Editor, QFileDialog
    from musedashcustom.collection import Collection

    app = QApplication.instance() or QApplication([])
    editor = Editor()
    editor.show()
    editor.dirty = True
    a, b = library

    def confirm(dialog):
        assert dialog.files() == [a, b]
        dialog.list.setCurrentRow(1)
        dialog.move(-1)
        assert dialog.files() == [b, a]
        dialog.append([a])
        assert dialog.files() == [b, a] and "同名" in dialog.status.text()
        dialog.remove()
        assert dialog.files() == [a]
        dialog.append([b])
        dialog.title.setText("测试曲包")
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(Collection, "exec", confirm)
    result = tmp_path / "collection.mdp"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **k: (str(result), "")
    )
    editor.open_inputs([a, b])
    assert editor.worker and editor.cancel_button.isVisible()
    deadline = time.monotonic() + 30
    while editor.worker and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert editor.dirty and editor.pack_button.isEnabled()
    assert inspect_pack(result)["pack"]["title"] == "测试曲包"
    editor.dirty = False
    editor.close()


def test_unpack_only_to_fresh_directory(library, tmp_path):
    a, b = library
    packed = tmp_path / "set.mdp"
    create_pack(library, packed, "set")
    out = tmp_path / "songs"
    assert main(["unpack", str(packed), "-o", str(out)]) == 0
    assert (out / "甲.mdm").read_bytes() == a.read_bytes()
    assert (out / "Blue.mdm").read_bytes() == b.read_bytes()
    (out / "Blue.mdm").write_bytes(b"my changes")
    assert main(["unpack", str(packed), "-o", str(out)]) == 1
    assert (out / "Blue.mdm").read_bytes() == b"my changes"


def test_unpack_rolls_back_if_second_member_is_invalid(library, tmp_path):
    packed = tmp_path / "damaged.mdp"
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("pack.json", '{"title":"sample"}')
        z.write(library[0], "a.mdm")
        z.writestr("b.mdm", b"bad data")
    folder = tmp_path / "out"
    assert main(["unpack", str(packed), "-o", str(folder)]) == 1
    assert not folder.exists()


def test_open_selected_song_preserves_entire_pack(library, tmp_path, monkeypatch):
    import time
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from musedashcustom.gui import QApplication, Editor, QInputDialog

    app = QApplication.instance() or QApplication([])
    file = tmp_path / "songs.mdp"
    create_pack(library, file, "sample")
    original = file.read_bytes()
    editor = Editor()
    editor.show()
    monkeypatch.setattr(QInputDialog, "getItem", lambda *a: ("Blue.mdm", True))
    editor.load(file)
    deadline = time.monotonic() + 30
    while editor.worker and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert editor.project and editor.project.title == "B", editor.status.text()
    assert editor.base() == tmp_path / "Blue-edit.mdm"
    assert editor.project.settings.levels == (2, 3)
    assert editor.close()
    assert file.read_bytes() == original
