"""Run CLI timing and memory probes on native_fixtures.py outputs only."""

import argparse
import json
import os
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

import psutil

# Input names are fixed. Never add --overwrite or write to the input directory.
SCENARIOS = {
    "open-180": ["check", "180.mdc"],
    "open-1020": ["check", "oversize.mdc"],
    "practice-1020": [
        "practice",
        "master.mdm",
        "--level",
        "3",
        "--range",
        "223.05",
        "231.05",
        "--dry-run",
    ],
    "preflight": ["generate", "180.mdc", "--variable", "--dry-run"],
    "rebuild": ["generate", "180.mdc", "--density", "85", "--dry-run"],
    "import-180": ["generate", "180.wav", "--dry-run"],
    "import-1020": ["generate", "1020.wav", "--dry-run"],
    "full": ["generate", "180.wav", "-o", "output.mdm"],
}


def measure(binary: Path, source: Path, case: str, timeout: float):
    command, name, *options = SCENARIOS[case]
    target = source / name
    if not target.is_file():
        raise ValueError(f"缺少测试输入 {name}，请先运行 native_fixtures.py")
    args = [binary, command, target, *options, "--json"]
    with tempfile.TemporaryDirectory(prefix="mdc-bench-") as directory:
        # Use a private working directory, including for FFmpeg and tempfiles.
        env = dict(os.environ, TEMP=directory, TMP=directory, TMPDIR=directory)
        with tempfile.TemporaryFile(dir=directory) as output:
            started = time.perf_counter()
            with subprocess.Popen(
                args, cwd=directory, env=env, stdout=output, stdin=subprocess.DEVNULL
            ) as proc:
                rss = tree = scratch = 0
                try:
                    parent = psutil.Process(proc.pid)
                    while proc.poll() is None:
                        if time.perf_counter() - started > timeout:
                            raise TimeoutError(f"{case} 超过 {timeout} 秒")
                        try:
                            children = parent.children(recursive=True)
                            main = parent.memory_info().rss
                            rss = max(rss, main)
                            tree = max(
                                tree, main + sum(p.memory_info().rss for p in children)
                            )
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass
                        scratch = max(scratch, pcm_bytes(Path(directory)))
                        time.sleep(0.01)
                except BaseException:
                    stop_tree(proc)
                    raise
            elapsed = time.perf_counter() - started
            if proc.returncode:
                raise subprocess.CalledProcessError(proc.returncode, args)
            output.seek(0)
            report = json.load(output)
            if command == "practice":
                ok = report.get("groups") == 240 and report.get("per_repeat") == 80
            elif command == "check":
                ok = report.get("ok")
            else:
                ok = report.get("charts")
            if (
                not ok
                or case == "full"
                and not (Path(directory) / "output.mdm").is_file()
            ):
                raise ValueError(f"{case} 命令没有成功返回")
        return {
            "seconds": round(elapsed, 4),
            "parent_mib": round(rss / 2**20, 2),
            "tree_mib": round(tree / 2**20, 2),
            "pcm_files_mib": round(scratch / 2**20, 2),
        }


def pcm_bytes(directory: Path):
    total = 0
    for item in directory.glob("*.pcm"):
        try:
            total += item.stat().st_size
        except FileNotFoundError:
            pass
    return total


def stop_tree(proc):
    try:
        children = psutil.Process(proc.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        return
    for p in reversed(children):
        try:
            p.kill()
        except psutil.NoSuchProcess:
            pass
    proc.kill()
    proc.wait()


def run(binary, source, cases, rounds, timeout):
    for case in cases:
        readings = []
        for i in range(rounds + 1):
            reading = measure(binary, source, case, timeout)
            if i:
                readings.append(reading)
            print(json.dumps({"case": case, "round": i, **reading}), flush=True)
        summary = {
            name: statistics.median(row[name] for row in readings)
            for name in readings[0]
        }
        print(json.dumps({"case": case, "round": "median", **summary}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--fixtures", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument(
        "--cases",
        nargs="+",
        choices=list(SCENARIOS),
        default=["open-180", "open-1020", "preflight", "full"],
    )
    args = parser.parse_args()
    if args.rounds < 1 or args.timeout < 1:
        parser.error("rounds 与 timeout 必须是正整数")
    run(
        args.binary.resolve(strict=True),
        args.fixtures.resolve(strict=True),
        args.cases,
        args.rounds,
        args.timeout,
    )


if __name__ == "__main__":
    main()
