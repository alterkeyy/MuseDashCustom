"""Check emitted charts against the pinned CustomAlbums parsing methods, without Unity."""

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
from itertools import groupby
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REVISION = "6db6c3f0c8843cd50b20a686b2bb0a084d2073d5"
FILES = {
    "BmsLoader.cs": "fcd5acaebaa3160130eba6a778570616b6c6d0c78f07a6d4b960b4a11454b455",
    "Data/Bms.cs": "66d74ae2df356289dda2d5847b23f6c5f4fee05a6a2c6f4a60a18275204a2552",
    "Data/BmsInfo.cs": "948f8aa8262b006dbe69ee3d779a67aeca2b4323834387e9161f0bd613c49651",
    "Data/AlbumInfo.cs": "c322106647376aca6c9a82634dbea8468bad2ad269ceab253a00a8de57bd3b6d",
}


PACK_FILES = {
    "Data/Pack.cs": "b4ea18672c1bdddaa493776330149be4d8400cf22c667fe541d8f769ba9eac69",
    "Managers/PackManager.cs": "96c064eade4eea828305b27a3d638da7620d7f61b32d9c31f93502abc998a8f6",
    "Managers/AlbumManager.cs": "a37d1a8916544c73e35537f2672d7f6a35912226a88322c4738a8f895ab44c33",
    "Albums/PackAlbum.cs": "bcefdfb00346760d466a62bb896b8e5e02e36bcd99eec824d4fe37b6fecb6c9e",
    "Utilities/PackExtensions.cs": "fa34c81c5d79515dc8412a64a5eb2a692318eb8baf29ecdf1350ed28a837e241",
}


def stage_pack(sources, work):
    build = ["using System.IO.Compression;\nnamespace CustomAlbums.Data;"]
    for path, marker in [
        ("Data/Pack.cs", "public class Pack"),
        ("Albums/PackAlbum.cs", "public class PackAlbum"),
    ]:
        src = sources[path]
        build.append(src[src.index(marker) :])
    ext = sources["Utilities/PackExtensions.cs"]
    build.append(
        "internal static class PackExtensions {"
        + ext[ext.index("    public static ZipArchive GetNestedZip") :]
    )
    manager = sources["Managers/PackManager.cs"]
    build.append(
        "internal static class PackManager {"
        + manager[
            manager.index("    internal static Pack CreatePack") : manager.index(
                "    internal static void AddPack"
            )
        ]
        + " public static void AddPack(Pack value) {} }"
    )
    album = sources["Managers/AlbumManager.cs"]
    build.append(
        "public static partial class AlbumManager {"
        + album[
            album.index("    public static Pack LoadPack") : album.index(
                "    public static Album LoadOne(string path)"
            )
        ]
        + "}"
    )
    (work / "Packs.cs").write_text("\n".join(build), encoding="utf-8")
    shutil.copyfile(HERE / "compat/PackBridge.cs", work / "PackBridge.cs")
    program = work / "Program.cs"
    program.write_text(
        "#define PACK\n" + program.read_text(encoding="utf-8"), encoding="utf-8"
    )


def stage(upstream, work, *, pack=False):
    sources = {}
    for name, checksum in (FILES | PACK_FILES if pack else FILES).items():
        code = (upstream / name).read_text(encoding="utf-8-sig").rstrip()
        if hashlib.sha256(code.encode()).hexdigest() != checksum:
            raise ValueError(f"{name} 不匹配上游 {REVISION}，停止编译")
        sources[name] = code
    loader = sources["BmsLoader.cs"]
    methods = loader[
        loader.index("    internal static Bms Load(") : loader.index(
            "        return accumulatedTime;"
        )
        + len("        return accumulatedTime;")
    ]
    (work / "BmsLoader.cs").write_text(
        "namespace CustomAlbums.Data;\ninternal static class BmsLoader {\n"
        + methods
        + "\n}\n}\n"
    )
    bms = sources["Data/Bms.cs"]
    defs = bms[
        bms.index("namespace CustomAlbums.Data;") : bms.index(
            "    public void InitNoteData()"
        )
    ]
    process = bms[bms.index("    public List<ProcessedNote> GetNoteData()") :]
    (work / "Bms.cs").write_text(
        defs
        + "    public void InitNoteData() => throw new InvalidOperationException();\n"
        + process
    )
    (work / "BmsInfo.cs").write_text(sources["Data/BmsInfo.cs"])
    album = sources["Data/AlbumInfo.cs"]
    album = album[album.index("namespace CustomAlbums.Data;") :].replace(
        "[JsonConverter(typeof(Converters.NumberConverter))]", ""
    )
    (work / "AlbumInfo.cs").write_text(
        "using System.Text.Json.Serialization;\n" + album
    )
    for name in ("Program.cs", "Bridge.cs"):
        shutil.copyfile(HERE / "compat" / name, work / name)
    if pack:
        stage_pack(sources, work)
    (work / "Probe.csproj").write_text("""<Project Sdk="Microsoft.NET.Sdk">
    <PropertyGroup>
      <OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework>
      <UseAppHost>false</UseAppHost><DisableTransitiveFrameworkReferenceDownloads>true</DisableTransitiveFrameworkReferenceDownloads><ImplicitUsings>enable</ImplicitUsings><NuGetAudit>false</NuGetAudit>
    </PropertyGroup>
</Project>""")
    (work / "NuGet.Config").write_text(
        "<configuration><packageSources><clear/></packageSources></configuration>"
    )


def native_call(binary, *args):
    return json.loads(
        subprocess.check_output(
            [binary, *args, "--json"], timeout=300, stdin=subprocess.DEVNULL
        )
    )


def native_charts(binary, path, member):
    # Extract only levels that were stored in the pack, excluding the
    # auto-filled tabs the editor creates for a single-difficulty album.
    with tempfile.TemporaryDirectory(prefix="studio-check-") as tmp:
        project = Path(tmp) / "readback.mdc"
        flags = ["--member=" + member] if member else []
        native_call(binary, "generate", path.resolve(), *flags, "-o", project)
        with zipfile.ZipFile(project) as archive:
            data = json.loads(archive.read("project.json"))
    return {
        int(i): [tuple(note) for note in data["charts"][str(i)]]
        for i in data["settings"]["levels"]
    }


def processed_notes(notes):
    """Pair MDC endpoints independently of the game's loader and Rust parser."""
    active = None
    last = -math.inf
    for t, items in groupby(notes, key=lambda n: n[0]):
        row = list(items)
        if not math.isfinite(t) or t <= last:
            raise ValueError("事件必须按时间排列")
        last = t
        if len(row) > 1 or row[0][2] == "0E":
            if active or sorted(row) != [(t, 11, "0E"), (t, 12, "0E")]:
                raise ValueError("双押必须同一时刻上下轨各一个，且不能与长按重叠")
            yield "0E", 11, t, 0
            yield "0E", 12, t, 0
            continue
        _, lane, code = row[0]
        if lane not in (11, 12) or code not in {
            "01",
            "02",
            "03",
            "04",
            "0A",
            "0F",
            "0G",
            "0H",
            "21",
            "22",
            "23",
        }:
            raise ValueError("轨道或音符类型无效")
        if active:
            start, held, kind = active
            if (lane, code) == (held, kind):
                yield code, lane, start, t - start
                active = None
                continue
            if lane == held or kind == "0G" or code in ("0F", "0G", "0H"):
                raise ValueError("长按期间只可在另一轨加入单点，连打期间需留空")
        if code in ("0F", "0G"):
            active = row[0]
        else:
            yield code, lane, t, 0
    if active:
        raise ValueError("长按或连打缺少终点")


def compare(path, result, limit_ms, *, native, member=None):
    parsed = native_charts(native, path, member)
    if set(result) != {str(level) for level in parsed}:
        raise ValueError("难度数量不一致")
    for level, notes in parsed.items():
        chart = result[str(level)]
        music = [n for n in chart["raw"] if n["Tone"] == "15" and n["Value"] == "10"]
        if (
            len(music) != 1
            or len(chart["raw"]) != len(notes) + 1
            or sum(n["Code"] == "10" for n in chart["notes"]) != 1
        ):
            raise ValueError("音乐事件错误")
        origin = music[0]["Time"]
        if not math.isfinite(origin):
            raise ValueError("无效音乐起点")
        expected = list(processed_notes(notes))
        actual = [
            (n["Code"], 12 - n["Lane"], n["Time"] - origin, n["Hold"])
            for n in chart["notes"]
            if n["Code"] != "10"
        ]
        if len(actual) != len(expected):
            raise ValueError(f"难度 {level} 处理后音符数不一致")
        worst = 0
        for a, b in zip(sorted(actual), sorted(expected)):
            if not all(math.isfinite(v) for v in a[2:]):
                raise ValueError("无效时间")
            if a[:2] != b[:2]:
                raise ValueError(f"音符映射不一致 {a[:2]} / {b[:2]}")
            worst = max(worst, 1000 * abs(a[2] - b[2]), 1000 * abs(a[3] - b[3]))
        print(
            f"{member or path.name} · {level} · raw={len(notes)} processed={len(actual)} max_delta_ms={worst:.4f}"
        )
        if worst > limit_ms:
            raise ValueError(f"时间偏差超过 {limit_ms} ms")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("albums", type=Path, nargs="+")
    parser.add_argument("--limit-ms", type=float, default=3.0)
    parser.add_argument(
        "--native",
        type=Path,
        required=True,
        help="使用指定的 Rust mdc 回读，支持 python3 -S",
    )
    args = parser.parse_args()
    native = args.native.resolve(strict=True)
    if not 0 < args.limit_ms < 1000:
        parser.error("limit-ms 应介于 0 与 1000 之间")
    for path, result in probe(args.upstream, args.albums, native=native):
        if path.suffix.lower() == ".mdp":
            compare_pack(path, result, args.limit_ms, native=native)
        else:
            compare(path, result, args.limit_ms, native=native)


def compare_pack(path, result, limit_ms, *, native):
    info = native_call(native, "probe", path.resolve())
    title, color, members = info["title"], info["color"], info["members"]
    if result["Title"] != title or result["TitleColorHex"] != color:
        raise ValueError("曲包元数据不一致")
    print(f"{path.name} · {title} · {len(result['items'])} tracks")
    for member, observed in zip(members, result["items"], strict=True):
        if observed["key"] != f"album_{member[:-4]}_{title}":
            raise ValueError("登记名称不一致")
        compare(path, observed["levels"], limit_ms, native=native, member=member)


def probe(upstream, albums, *, native):
    pack = False
    for path in albums:
        if path.suffix.lower() not in {".mdm", ".mdp"}:
            raise ValueError("原生对照只接受 MDM 或 MDP")
        pack |= path.suffix.lower() == ".mdp"
        native_call(native, "check", path.resolve(), "--deep")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        stage(upstream, work, pack=pack)
        env = dict(
            os.environ,
            DOTNET_CLI_HOME=tmp,
            DOTNET_CLI_TELEMETRY_OPTOUT="1",
            DOTNET_NOLOGO="1",
        )
        subprocess.run(
            [
                "dotnet",
                "build",
                "--disable-build-servers",
                "-p:UseSharedCompilation=false",
                "-v:q",
            ],
            cwd=work,
            env=env,
            check=True,
            timeout=120,
        )
        for path in albums:
            result = subprocess.check_output(
                ["dotnet", "bin/Debug/net8.0/Probe.dll", path.resolve()],
                cwd=work,
                env=env,
                timeout=90,
            )
            yield path, json.loads(result)


if __name__ == "__main__":
    main()
