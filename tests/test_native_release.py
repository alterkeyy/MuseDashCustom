"""Exercise release integrity checks without compiling Rust or running payloads."""

import io
import json
import tarfile
import zipfile
from pathlib import Path

import pytest

from scripts.verify_native import MANIFEST, SOURCE, file_digest, verify

COMMIT = "a" * 40
VERSION = "0.6.0-alpha.1"


def manifest(folder, *, recursive=False):
    hashes = [
        f"{file_digest(p)}  {p.relative_to(folder).as_posix()}\n"
        for p in sorted(folder.rglob("*") if recursive else folder.iterdir())
        if p.is_file() and p.name != MANIFEST
    ]
    (folder / MANIFEST).write_text("".join(hashes), encoding="utf8")


def sources(root: Path):
    repo = Path(__file__).resolve().parents[1]
    with zipfile.ZipFile(root / SOURCE, "x") as z:
        z.comment = COMMIT.encode()
        for key in ["AGENTS.md", "web/src/main.tsx"]:
            z.write(repo / key, key)
        pkg = {"name": "studio", "version": VERSION}
        z.writestr("package.json", json.dumps(pkg))
        z.writestr("package-lock.json", json.dumps({**pkg, "packages": {"": pkg}}))
        z.writestr("src-tauri/tauri.conf.json", "{}")
        info = f'name = "studio"\nversion = "{VERSION}"\n'
        z.writestr("src-tauri/Cargo.toml", "[package]\n" + info)
        z.writestr("src-tauri/Cargo.lock", "[[package]]\n" + info)


def product(root: Path, windows: bool, *, manual=False, practice=False):
    name = f"MuseDashCustom-{VERSION}-" + ("windows-x64" if windows else "linux-x64")
    directory = root / name
    directory.mkdir()
    spec = {
        "version": VERSION,
        "commit": COMMIT,
        "target": "x86_64-pc-windows-gnu" if windows else "linux-x64",
        "includes_history": False,
        "example": {"ok": True, "charts": {"1": {}, "2": {}, "3": {}}},
    }
    (directory / "BUILD.json").write_text(json.dumps(spec), encoding="utf8")
    files = ["Orbit.mdc", "Orbit.mdm", "Orbit-guide-3.ogg", "README.md"]
    if windows:
        files += ["WebView2Loader.dll", "musedash-studio.exe", "mdc.exe", "start.cmd"]
    else:
        files += ["mdc", "musedash-studio", "start.sh"]
    for file in files:
        (directory / file).write_bytes(b"sample")
    if manual:
        image = "images/studio-06/test.png"
        (directory / image).parent.mkdir(parents=True)
        (directory / image).write_bytes(b"illustration")
        (directory / "README.md").write_text(
            "[screen](" + image + ")", encoding="utf-8"
        )
        (directory / "COMPATIBILITY.md").write_text("format", encoding="utf-8")
        spec["guide_assets"] = [image]
        (directory / "BUILD.json").write_text(json.dumps(spec), encoding="utf-8")
    if practice:
        (directory / "Orbit-practice.mdm").write_bytes(b"training")
        spec["practice"] = {
            "ok": True,
            "charts": {"3": {"objects": 30}},
            "duration_seconds": 20.25,
        }
        for file, field in [
            ("Orbit.mdm", "example"),
            ("Orbit-practice.mdm", "practice"),
        ]:
            spec[field].update(
                sha256=file_digest(directory / file),
                file_bytes=(directory / file).stat().st_size,
            )
        (directory / "BUILD.json").write_text(json.dumps(spec), encoding="utf8")
    manifest(directory, recursive=manual)
    if windows:
        path = root / (name + ".zip")
        with zipfile.ZipFile(path, "x") as z:
            for file in directory.rglob("*"):
                z.write(file, name + "/" + file.relative_to(directory).as_posix())
    else:
        path = root / (name + ".tar.gz")
        with tarfile.open(path, "w:gz") as tar:
            tar.add(directory, arcname=name)
    manifest(root)
    return directory, path


def test_complete_native_handoff_and_revision_mismatch(tmp_path):
    sources(tmp_path)
    product(tmp_path, False)
    win, _ = product(tmp_path, True)
    assert len(verify(tmp_path, COMMIT, VERSION)["targets"]) == 2
    with pytest.raises(ValueError, match="提交"):
        verify(tmp_path, "f" * 40)
    with pytest.raises(ValueError, match="版本"):
        verify(tmp_path, version="0.6.0")
    (win / "mdc.exe").write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        verify(tmp_path)


def test_duplicate_manifest_row_and_foreign_zip_member_are_rejected(tmp_path):
    sources(tmp_path)
    folder, path = product(tmp_path, True)
    with (folder / MANIFEST).open("a", encoding="utf8") as stream:
        stream.write(f"{file_digest(folder / 'mdc.exe')}  mdc.exe\n")
    with pytest.raises(ValueError, match="重复"):
        verify(tmp_path)
    manifest(folder)
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("../spill.txt", "untrusted")
    manifest(tmp_path)
    with pytest.raises(ValueError, match="额外"):
        verify(tmp_path)
    assert not (tmp_path / "spill.txt").exists()


def test_tar_must_match_unpacked_contents_even_when_outer_hash_matches(tmp_path):
    sources(tmp_path)
    folder, path = product(tmp_path, False)
    with tarfile.open(path, "w:gz") as tar:
        item = tarfile.TarInfo(folder.name + "/mdc")
        item.size = 6
        tar.addfile(item, io.BytesIO(b"edited"))
    manifest(tmp_path)
    with pytest.raises(ValueError, match="压缩内容不一致"):
        verify(tmp_path)


def test_linked_images_are_verified_on_both_platforms(tmp_path):
    sources(tmp_path)
    product(tmp_path, True, manual=True)
    folder, _ = product(tmp_path, False, manual=True)
    assert len(verify(tmp_path)["targets"]) == 2
    image = folder / "images/studio-06/test.png"
    image.write_bytes(b"modified")
    with pytest.raises(ValueError, match="SHA-256"):
        verify(tmp_path)
    image.write_bytes(b"illustration")
    (folder / "README.md").write_text(
        "[other](images/studio-06/other.png)", encoding="utf-8"
    )
    manifest(folder, recursive=True)
    with pytest.raises(ValueError, match="手册插图"):
        verify(tmp_path)


def test_manual_only_allows_the_reviewed_image_subtree(tmp_path):
    sources(tmp_path)
    folder, _ = product(tmp_path, True, manual=True)
    (folder / "images/studio-06/foreign.txt").write_text("extras")
    manifest(folder, recursive=True)
    with pytest.raises(ValueError, match="无效的手册插图"):
        verify(tmp_path)


def test_practice_sample_identity_must_match_the_build_record(tmp_path):
    sources(tmp_path)
    product(tmp_path, True, manual=True, practice=True)
    folder, _ = product(tmp_path, False, manual=True, practice=True)
    assert len(verify(tmp_path)["targets"]) == 2
    (folder / "Orbit-practice.mdm").write_bytes(b"changed")
    manifest(folder, recursive=True)
    with pytest.raises(ValueError, match="示例摘要"):
        verify(tmp_path)


def test_cross_build_cannot_omit_an_example_on_one_platform(tmp_path):
    sources(tmp_path)
    product(tmp_path, False, practice=True)
    product(tmp_path, True)
    with pytest.raises(ValueError, match="不同平台"):
        verify(tmp_path)


def test_linux_stable_requires_notices_and_desktop_integration(tmp_path, monkeypatch):
    monkeypatch.setitem(globals(), "VERSION", "1.0.0")
    sources(tmp_path)
    folder, _ = product(tmp_path, False)
    with pytest.raises(ValueError, match="许可"):
        verify(tmp_path)
    for name in [
        "LICENSE",
        "musedash-studio.desktop",
        "musedash-studio.xml",
        "icon.png",
    ]:
        (folder / name).write_bytes(b"example")
    (folder / "THIRD_PARTY_NOTICES.txt").touch()
    manifest(folder)
    with pytest.raises(ValueError, match="许可"):
        verify(tmp_path)
