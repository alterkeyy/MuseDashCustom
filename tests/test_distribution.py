import zipfile
import pytest
from scripts import build_portable, release


@pytest.mark.parametrize("name", build_portable.PRODUCTS)
def test_existing_media_protected(tmp_path, name):
    file = tmp_path / name
    file.write_bytes(b"personal project")
    with pytest.raises(FileExistsError):
        build_portable.publish(tmp_path)
    assert file.read_bytes() == b"personal project"
    assert list(tmp_path.iterdir()) == [file]


def test_stage_failure_does_not_clobber_existing_demo(tmp_path, monkeypatch):
    file = tmp_path / "Orbit.mdc"
    file.write_bytes(b"original")

    def fail(folder):
        (folder / "Orbit.mdc").write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr(build_portable, "build", fail)
    with pytest.raises(OSError):
        build_portable.publish(tmp_path, True)
    assert file.read_bytes() == b"original"


def test_source_extraction_confined(tmp_path):
    source = tmp_path / "src.zip"
    with zipfile.ZipFile(source, "w") as z:
        z.writestr("../outside.txt", "no")
    with pytest.raises(ValueError):
        release.source_tree(source, tmp_path / "stage")
    assert not (tmp_path / "outside.txt").exists()
