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


def test_release_asset_requires_matching_digest(monkeypatch, tmp_path):
    import hashlib
    import io
    import json
    from scripts import ci_assets

    def simulate(digest, body):
        def fetch(url, timeout):
            if url.startswith("https://api.github.com/"):
                return io.BytesIO(
                    json.dumps(
                        {"assets": [dict(name="runtime-x86_64", digest=digest)]}
                    ).encode()
                )
            return io.BytesIO(body)

        monkeypatch.setattr(ci_assets, "urlopen", fetch)

    target = tmp_path / "runtime"
    for wrong in (None, "sha256:" + "0" * 64):
        simulate(wrong, b"data")
        with pytest.raises(ValueError):
            ci_assets.checked_asset("type2-runtime", "runtime-x86_64", target)
        assert not target.exists()
    simulate("sha256:" + hashlib.sha256(b"data").hexdigest(), b"data")
    ci_assets.checked_asset("type2-runtime", "runtime-x86_64", target)
    assert target.read_bytes() == b"data"


def test_example_cannot_replace_existing_song(tmp_path):
    from musedashcustom.demo import synthesize

    source = tmp_path / "Orbit.wav"
    source.write_bytes(b"personal recording")
    with pytest.raises(FileExistsError):
        synthesize(source)
    assert source.read_bytes() == b"personal recording"
