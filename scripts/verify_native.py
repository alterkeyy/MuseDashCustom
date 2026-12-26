"""Check a complete native handoff without extracting or executing its contents."""

import argparse
import hashlib
import json
import re
import stat
import tarfile
import tomllib
import zipfile
from pathlib import Path

MANIFEST = "SHA256SUMS"
SOURCE = "MuseDashCustom-src.zip"
HISTORY = "MuseDashCustom.bundle"
SAMPLES = {"Orbit.mdc", "Orbit.mdm", "Orbit-guide-3.ogg"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(stream):
    sha = hashlib.sha256()
    for block in iter(lambda: stream.read(262144), b""):
        sha.update(block)
    return sha.hexdigest()


def file_digest(path):
    with path.open("rb") as stream:
        return digest(stream)


def checked_files(folder: Path, *, root=False):
    files = {}
    for path in folder.iterdir():
        require(not path.is_symlink(), f"发现符号链接 {path.name}")
        if root and path.is_dir():
            continue
        require(path.is_file(), f"不是普通文件 {path.name}")
        if path.name != MANIFEST:
            files[path.name] = file_digest(path)
    manifest = folder / MANIFEST
    require(manifest.stat().st_size < 1024 * 1024, "校验清单过大")
    listed = {}
    for line in manifest.read_text(encoding="utf8").splitlines():
        match = re.fullmatch(r"([a-f0-9]{64})  ([^/\\]+)", line)
        require(match is not None, "校验行格式错误")
        checksum, name = match.groups()
        require(name not in listed, f"校验项重复 {name}")
        listed[name] = checksum
    require(files == listed, f"{folder.name} 的文件清单或 SHA-256 不匹配")
    return files


def check_contents(path: Path, product: Path, hashes: dict):
    # Names come from an already verified, flat directory. Reject everything
    # else before reading its data, including alternate paths and duplicates.
    names = {
        product.name + "/" + key: ((product / key).stat().st_size, value)
        for key, value in hashes.items()
    }

    def read(name, size, opener):
        require(name in names, f"压缩包出现额外或重复成员 {name}")
        expected_size, checksum = names.pop(name)
        require(size == expected_size, f"{name} 大小错误")
        with opener() as stream:
            require(digest(stream) == checksum, f"{name} 压缩内容不一致")

    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            for item in z.infolist():
                kind = stat.S_IFMT(item.external_attr >> 16)
                if item.is_dir() and item.filename == product.name + "/":
                    require(kind in (0, stat.S_IFDIR), "无效的 ZIP 根目录")
                    continue
                require(kind in (0, stat.S_IFREG), "ZIP 中出现非普通文件")
                read(item.filename, item.file_size, lambda row=item: z.open(row))
    else:
        with tarfile.open(path, "r|gz") as tar:
            for item in tar:
                if item.isdir() and item.name == product.name:
                    continue
                require(item.isfile(), "tar 包中出现非普通文件")
                read(item.name, item.size, lambda row=item: tar.extractfile(row))
    require(not names, f"{path.name} 缺少交付文件")


def source_info(path):
    with zipfile.ZipFile(path) as z:
        require(re.fullmatch(rb"[0-9a-f]{40,64}", z.comment), "源码缺少提交号")
        commit = z.comment.decode("ascii")
        members = set(z.namelist())
        require(len(members) == len(z.infolist()), "源码存在重名文件")
        required = {
            "AGENTS.md",
            "package.json",
            "package-lock.json",
            "src-tauri/Cargo.toml",
            "src-tauri/Cargo.lock",
            "src-tauri/tauri.conf.json",
            "web/src/main.tsx",
        }
        require(required <= members, "源码不完整")
        for key in required:
            require(z.getinfo(key).file_size < 4 * 1024 * 1024, f"{key} 过大")
        cargo = tomllib.loads(z.read("src-tauri/Cargo.toml").decode())["package"]
        pkg = json.loads(z.read("package.json"))
        lock = json.loads(z.read("package-lock.json"))
        tauri = json.loads(z.read("src-tauri/tauri.conf.json"))
        versions = [pkg["version"], lock["version"], lock["packages"][""]["version"]]
        require(pkg["name"] == cargo["name"], "前后端名称不同")
        version = cargo["version"]
        versions.append(tauri.get("version", version))
        packages = tomllib.loads(z.read("src-tauri/Cargo.lock").decode())["package"]
        versions.append(
            next(p["version"] for p in packages if p["name"] == cargo["name"])
        )
        require(all(v == version for v in versions), "源码版本不一致")
        return commit, version


def verify(folder: Path, expected=None, version=None):
    top = checked_files(folder, root=True)
    require(SOURCE in top, "缺少源码压缩包")
    commit, current = source_info(folder / SOURCE)
    require(not expected or expected == commit, "提交号与预期不符")
    require(not version or version == current, "版本与预期不符")
    targets, media = [], {}
    artifacts = {SOURCE, HISTORY} if HISTORY in top else {SOURCE}
    for product in sorted(p for p in folder.iterdir() if p.is_dir()):
        files = checked_files(product)
        require("BUILD.json" in files, "缺少构建记录")
        require((product / "BUILD.json").stat().st_size < 1024 * 1024, "构建记录过大")
        record = json.loads((product / "BUILD.json").read_text(encoding="utf8"))
        require(
            record["commit"] == commit and record["version"] == current,
            "构建记录与源码不符",
        )
        require(record["includes_history"] == (HISTORY in top), "历史包标识不一致")
        require(
            record["example"]["ok"]
            and set(record["example"]["charts"]) == {"1", "2", "3"},
            "示例校验记录不完整",
        )
        target = record["target"]
        platform = "windows-x64" if target == "x86_64-pc-windows-gnu" else target
        require(
            product.name == f"MuseDashCustom-{current}-{platform}",
            "平台目录或版本名不符",
        )
        windows = platform.startswith(("windows-", "win32-"))
        suffix = ".exe" if windows else ""
        required = {
            "README.md",
            "mdc" + suffix,
            "musedash-studio" + suffix,
            "start.cmd" if windows else "start.sh",
        } | SAMPLES
        if target == "x86_64-pc-windows-gnu":
            required.add("WebView2Loader.dll")
        require(required <= files.keys(), "便携包缺少程序、启动器、示例或加载器")
        for key in SAMPLES:
            require(
                media.setdefault(key, files[key]) == files[key], "不同平台的示例不一致"
            )
        bundle = product.name + (".zip" if windows else ".tar.gz")
        require(bundle in top, f"缺少 {bundle}")
        files[MANIFEST] = file_digest(product / MANIFEST)
        check_contents(folder / bundle, product, files)
        targets.append(target)
        artifacts.add(bundle)
    require(targets and artifacts == top.keys(), "平台或交付文件不完整")
    return {
        "version": current,
        "commit": commit,
        "targets": targets,
        "history": HISTORY in top,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--commit")
    parser.add_argument("--version")
    args = parser.parse_args()
    try:
        result = verify(args.folder, args.commit, args.version)
    except (
        OSError,
        KeyError,
        ValueError,
        tarfile.TarError,
        zipfile.BadZipFile,
        StopIteration,
    ) as error:
        parser.error(f"交付校验失败。{error}")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
