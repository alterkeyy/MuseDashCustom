"""Build an offline handoff from the current commit in an isolated staging tree."""

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    command = ["git"]
    if not (ROOT / ".git/HEAD").exists() and (ROOT / ".localgit/HEAD").is_file():
        command += ["--git-dir=.localgit", "--work-tree=."]
    return subprocess.check_output(
        [*command, *map(str, args)], cwd=ROOT, text=True
    ).strip()


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(root, *args):
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PYTHONPATH"))
    }
    subprocess.run([sys.executable, *map(str, args)], check=True, cwd=root, env=env)


def source_tree(archive, root):
    with zipfile.ZipFile(archive) as z:
        for entry in z.infolist():
            target = root / entry.filename
            if not target.resolve().is_relative_to(root.resolve()) or stat.S_ISLNK(
                entry.external_attr >> 16
            ):
                raise ValueError("不支持仓库外路径或符号链接")
            z.extract(entry, root)
            if entry.external_attr >> 16 & 0o111:
                target.chmod(0o755)


def handoff(folder, history=False):
    head = git("rev-parse", "HEAD")
    folder = folder.resolve()
    if os.path.lexists(folder):
        raise FileExistsError(f"目标已存在，请更换交付目录 {folder}")
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmp:
        base = Path(tmp)
        root = base / "MuseDashCustom"
        result = base / "delivery"
        result.mkdir()
        source = result / "MuseDashCustom-src.zip"
        git("archive", "--format=zip", "-o", source, head)
        source_tree(source, root)
        config = tomllib.loads((root / "pyproject.toml").read_text())
        version = config["project"]["version"]
        run(root, "scripts/build_portable.py", "--output", result)
        run(root, "-m", "build", "--no-isolation", "--wheel", "-o", result)
        run(
            root, result / "MuseDashCustom.pyz", "check", result / "Orbit.mdm", "--deep"
        )
        run(
            root,
            result / "MuseDashCustom.pyz",
            "check",
            result / "Studio-Sessions.mdp",
            "--deep",
        )
        with tempfile.TemporaryDirectory() as check:
            run(
                root,
                result / "MuseDashCustom.pyz",
                "generate",
                result / "Orbit.mdc",
                "-o",
                check,
            )
            run(root, "launch.py", "check", Path(check) / "Orbit.mdm")
        if history:
            bundle = result / "MuseDashCustom.bundle"
            if git("rev-parse", "HEAD") != head:
                raise ValueError("构建期间 HEAD 发生变化")
            git("bundle", "create", bundle, "HEAD", git("symbolic-ref", "HEAD"))
            git("bundle", "verify", bundle)
            if not git("bundle", "list-heads", bundle, "HEAD").startswith(head + " "):
                raise ValueError("Git 归档版本不一致")
        (result / "BUILD.json").write_text(
            json.dumps(
                dict(
                    version=version,
                    commit=head,
                    history=history,
                    python=sys.version.split()[0],
                ),
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        combined = result / f"MuseDashCustom-{version}.zip"
        artifacts = sorted(x for x in result.iterdir() if x != source)
        with (
            zipfile.ZipFile(combined, "w", zipfile.ZIP_DEFLATED) as z,
            zipfile.ZipFile(source) as src,
        ):
            for entry in src.infolist():
                raw = src.read(entry)
                entry.filename = "MuseDashCustom/" + entry.filename
                z.writestr(entry, raw)
            for file in artifacts:
                z.write(file, "MuseDashCustom/dist/" + file.name)
        with zipfile.ZipFile(combined) as z:
            if z.testzip():
                raise ValueError("交付包 CRC 校验失败")
        manifest = "".join(f"{digest(f)}  {f.name}\n" for f in sorted(result.iterdir()))
        (result / "SHA256SUMS").write_text(manifest, encoding="ascii", newline="\n")
        result.rename(folder)
        print(f"Verified {head[:12]} · {folder / combined.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument(
        "--include-history",
        action="store_true",
        help="包含本地分支历史，仅在适合交付历史时启用",
    )
    args = parser.parse_args()
    handoff(args.output, args.include_history)
