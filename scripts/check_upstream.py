"""Check emitted charts against the pinned CustomAlbums parsing methods, without Unity."""

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
REVISION = "6db6c3f0c8843cd50b20a686b2bb0a084d2073d5"
FILES = {
    "BmsLoader.cs": "fcd5acaebaa3160130eba6a778570616b6c6d0c78f07a6d4b960b4a11454b455",
    "Data/Bms.cs": "66d74ae2df356289dda2d5847b23f6c5f4fee05a6a2c6f4a60a18275204a2552",
    "Data/BmsInfo.cs": "948f8aa8262b006dbe69ee3d779a67aeca2b4323834387e9161f0bd613c49651",
    "Data/AlbumInfo.cs": "c322106647376aca6c9a82634dbea8468bad2ad269ceab253a00a8de57bd3b6d",
}


def stage(upstream, work):
    sources = {}
    for name, checksum in FILES.items():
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
    (work / "Probe.csproj").write_text("""<Project Sdk="Microsoft.NET.Sdk">
    <PropertyGroup>
      <OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework>
      <UseAppHost>false</UseAppHost><DisableTransitiveFrameworkReferenceDownloads>true</DisableTransitiveFrameworkReferenceDownloads><ImplicitUsings>enable</ImplicitUsings><NuGetAudit>false</NuGetAudit>
    </PropertyGroup>
</Project>""")
    (work / "NuGet.Config").write_text(
        "<configuration><packageSources><clear/></packageSources></configuration>"
    )


def compare(path, result, limit_ms):
    from musedashcustom.album import validate
    from musedashcustom.gameplay import groups

    parsed = {}
    validate(path, parsed=parsed)
    if set(map(int, result)) != set(parsed):
        raise ValueError("难度数量不一致")
    for level, (notes, _) in parsed.items():
        chart = result[str(level)]
        music = [n for n in chart["raw"] if n["Tone"] == "15" and n["Value"] == "10"]
        if (
            len(music) != 1
            or len(chart["raw"]) != len(notes) + 1
            or sum(n["Code"] == "10" for n in chart["notes"]) != 1
        ):
            raise ValueError("音乐事件错误")
        origin = music[0]["Time"]
        expected = []
        for obj in groups(notes):
            hold = obj[0][2] in ("0F", "0G")
            for t, lane, code in obj[:1] if hold else obj:
                expected.append((code, lane, t, obj[-1][0] - t if hold else 0))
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
            f"{path.name} · {level} · raw={len(notes)} processed={len(actual)} max_delta_ms={worst:.4f}"
        )
        if worst > limit_ms:
            raise ValueError(f"时间偏差超过 {limit_ms} ms")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("albums", type=Path, nargs="+")
    parser.add_argument("--limit-ms", type=float, default=3.0)
    args = parser.parse_args()
    if not 0 < args.limit_ms < 1000:
        parser.error("limit-ms 应介于 0 与 1000 之间")
    for path, result in probe(args.upstream, args.albums):
        compare(path, result, args.limit_ms)


def probe(upstream, albums):
    from musedashcustom.album import validate

    for path in albums:
        validate(path)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        stage(upstream, work)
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
