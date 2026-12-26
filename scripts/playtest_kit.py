"""Prepare offline game acceptance material from a verified local build.

Only the repository's original examples are used. No game directory, system
configuration, user media or player profile is inspected or changed.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SINGLE = "Orbit.mdm"
PACK = "Studio-Sessions.mdp"
NAMES = ("简单", "困难", "大师")
SPECIAL = {"长按释放": "0F", "双押": "0E", "连打": "0G", "齿轮": "0H"}
PENDING = "待验收"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def cases(single, pack):
    if (
        single["title"] != "Orbit"
        or pack["members"] != ["Orbit.mdm", "Aurora.mdm"]
        or pack["albums"][0]
        != {k: v for k, v in single.items() if k not in {"sha256", "file_bytes"}}
    ):
        raise ValueError("曲包排序或 Orbit 回读不一致")
    if [a["title"] for a in pack["albums"]] != ["Orbit", "Aurora"]:
        raise ValueError("样曲名称不匹配")
    for system in ["Windows", "Linux / Proton"]:
        for file, report, tracks in [
            (SINGLE, single, [single]),
            (PACK, pack, pack["albums"]),
        ]:
            for song in tracks:
                if set(song["charts"]) != {"1", "2", "3"}:
                    raise ValueError("示例需要三档谱面")
                for index, level in enumerate(NAMES, 1):
                    chart = song["charts"][str(index)]
                    yield {
                        "平台": system,
                        "安装文件": file,
                        "曲名": song["title"],
                        "难度": level,
                        "场景": song["scene"],
                        "组数": chart["objects"],
                        "文件 SHA-256": report["sha256"],
                        "游戏版本": "",
                        "模组版本": "",
                        "Proton 版本": "" if system.startswith("Linux") else "不适用",
                        "音频设备": "",
                        "选曲信息": PENDING,
                        "试听": PENDING,
                        "开局": PENDING,
                        "空中轨": PENDING,
                        "地面轨": PENDING,
                        **{
                            name: (PENDING if chart["types"].get(code) else "不适用")
                            for name, code in SPECIAL.items()
                        },
                        "变速过渡": PENDING if song["title"] == "Aurora" else "不适用",
                        "结算": PENDING,
                        "开头偏差 ms": "",
                        "中段偏差 ms": "",
                        "末尾偏差 ms": "",
                        "复现步骤和测量方法": "",
                        "结论": PENDING,
                    }


def worksheet(directory, single, pack, build):
    rows = list(cases(single, pack))
    with (directory / "Playtest.csv").open(
        "x", newline="", encoding="utf-8-sig"
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (directory / "README.md").write_text(
        f"""# Studio {build["version"]} · 实机验收

制谱器提交 `{build["commit"]}`。两首均为本项目自制测试素材。18 项游戏验收均待执行，校验和确认文件内容，无法代替实际游玩。

1. 先解压测试套件。在同一套 CustomAlbums 环境中一次只放入一种测试文件，避免两份 Orbit 同时出现。保留自己的原有作品，不要覆盖同名文件。
2. 独立单曲使用 `{SINGLE}`，合集使用 `{PACK}`。两个平台使用同一份文件。放入已配置的 Custom_Albums 前，可在工作室「工具 → 深度校验」中对照下表。
3. Windows 和 Linux / Proton 分别测试单曲三档、合集两首各三档。在 Playtest.csv 逐行记录版本、选曲、操作和结算。未出现的特殊组合已标记为不适用。Aurora 第 9 小节从 128 提升到 152 BPM，第 17 小节回到 128 BPM。
4. 有测量条件时记录开头、中段和末尾的偏差。音符晚于声音填正值，早于声音填负值。只有主观听感时将毫秒列留空，把现象和复现步骤写到备注。

| 文件 | SHA-256 |
| --- | --- |
| {SINGLE} | `{single["sha256"]}` |
| {PACK} | `{pack["sha256"]}` |

CSV 可另存副本用于记录。原始校验清单只对应未填写的版本。
""",
        encoding="utf8",
    )


def build_kit(binary, product, destination):
    from examples import aurora

    binary = binary.resolve(strict=True)
    product = product.resolve(strict=True)
    if destination.suffix.lower() != ".zip":
        raise ValueError("请指定新的 ZIP 文件")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    record = json.loads((product / "BUILD.json").read_text(encoding="utf8"))
    if digest(product / SINGLE) != record["example"]["sha256"]:
        raise ValueError("Orbit 与便携包构建记录不符")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as folder:
        root = Path(folder)
        data = root / "Playtest"
        data.mkdir()

        def run(*args):
            return json.loads(
                subprocess.check_output(
                    [binary, *args, "--json"],
                    cwd=root,
                    stdin=subprocess.DEVNULL,
                    timeout=240,
                )
            )

        if run("doctor")["version"] != record["version"]:
            raise ValueError("制谱器与便携包版本不一致")
        shutil.copyfile(product / SINGLE, data / SINGLE)
        source = root / "Aurora.wav"
        output = root / "Aurora.mdm"
        aurora.synthesize(source)
        changes = ",".join(f"{bar}={bpm}" for bar, bpm in aurora.CHANGES)
        run(
            "generate",
            source,
            "--bpm",
            str(aurora.BPM),
            "--tempo-map",
            changes,
            "--scene",
            "scene_02",
            "--author",
            "MuseDashCustom",
            "--style",
            "alternate",
            "--features",
            "all",
            "-o",
            output,
        )
        with zipfile.ZipFile(output) as z:
            for level in range(1, 4):
                lines = z.read(f"map{level}.bms").decode("utf8").splitlines()
                for bar, bpm in aurora.CHANGES:
                    if f"#{bar:03}03:{bpm:02X}" not in lines:
                        raise ValueError("变速通道与示例时间表不符")
        run(
            "pack",
            data / SINGLE,
            output,
            "--title",
            "Studio Sessions",
            "-o",
            data / PACK,
        )
        single, pack = [run("check", data / file, "--deep") for file in (SINGLE, PACK)]
        for file, report in [(SINGLE, single), (PACK, pack)]:
            if digest(data / file) != report["sha256"]:
                raise ValueError("深检与本地文件摘要不符")
        worksheet(data, single, pack, record)
        lines = [f"{digest(file)}  {file.name}\n" for file in sorted(data.iterdir())]
        (data / "SHA256SUMS").write_text("".join(lines), encoding="utf8", newline="\n")
        with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_DEFLATED) as kit:
            for path in sorted(data.iterdir()):
                kit.write(path, "Playtest/" + path.name)
    return digest(destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True, help="本机构建的 mdc")
    parser.add_argument(
        "--product", type=Path, required=True, help="已校验的便携包目录"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(build_kit(args.binary, args.product, args.output), args.output.name)
