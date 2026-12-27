// Build and verify an offline handoff from a clean checkout. No publishing.
import { homedir } from "node:os";
import { writeNotices } from "./native-notices.mjs";
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import {
  nativeInfo,
  releaseFlags,
  checkBinaryVersion,
  checksums,
  copyManual,
} from "./native-info.mjs";
import {
  copyFileSync,
  readFileSync,
  existsSync,
  mkdirSync,
  rmSync,
  lstatSync,
  mkdtempSync,
  renameSync,
  writeFileSync,
} from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import process from "node:process";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
process.chdir(root);
const execute = promisify(execFile);
async function run(file, args, options = {}) {
  const result = execute(file, args, {
    encoding: "utf8",
    maxBuffer: 16 * 1024 * 1024,
    windowsHide: true,
    ...options,
  });
  if (file === process.execPath || file === "cargo") {
    result.child.stderr.pipe(process.stderr, { end: false });
    if (file === process.execPath)
      result.child.stdout.pipe(process.stdout, { end: false });
  }
  return (await result).stdout;
}
const git = async (...args) => (await run("git", args)).trim();
if (
  !process.env.GIT_DIR &&
  existsSync(".localgit/HEAD") &&
  !existsSync(".git/HEAD")
) {
  process.env.GIT_DIR = resolve(".localgit");
  process.env.GIT_WORK_TREE = root;
}
const flagsAllowed = ["--history", "--windows-gnu"];
for (const option of process.argv.slice(2).filter((v) => v.startsWith("--"))) {
  if (!flagsAllowed.includes(option)) throw Error("未知选项 " + option);
}
const cross = process.argv.includes("--windows-gnu");
if (cross && process.platform !== "linux")
  throw Error("--windows-gnu 用于 Linux 交叉编译");
const commit = await git("rev-parse", "HEAD");
const info = await nativeInfo();
const { version, targetDirectory } = info;
const windows = process.platform === "win32";
const target = (windows ? "windows" : process.platform) + "-" + process.arch;
const name = "MuseDashCustom-" + version + "-" + target;
const folders = process.argv.slice(2).filter((v) => !flagsAllowed.includes(v));
if (folders.length > 1) throw Error("请只指定一个交付目录");
const destination = resolve(folders[0] || join("dist", name));
const clean = async () => {
  if (
    (await git("status", "--porcelain")) !== "" ||
    (await git("rev-parse", "HEAD")) !== commit
  )
    throw Error("请从同一干净提交构建");
  if (lstatSync(destination, { throwIfNoEntry: false }))
    throw Error("目录已存在，请指定新的交付目录");
};
await clean();
if (process.platform === "linux") {
  process.env.CARGO_ENCODED_RUSTFLAGS = releaseFlags(
    process.env,
    homedir(),
    root,
  );
  delete process.env.RUSTFLAGS;
}
await run(process.execPath, [
  "node_modules/@tauri-apps/cli/tauri.js",
  "build",
  "--no-bundle",
]);
await clean();
mkdirSync(dirname(destination), { recursive: true });
const stage = mkdtempSync(join(dirname(destination), ".studio-"));
try {
  const product = join(stage, name);
  mkdirSync(product);
  const suffix = windows ? ".exe" : "";
  for (const binary of ["musedash-studio", "mdc"]) {
    const file = binary + suffix;
    const binary = join(product, file);
    copyFileSync(join(targetDirectory, "release", file), binary);
    if (process.platform === "linux") {
      const data = readFileSync(binary);
      if ([root, homedir()].some((dir) => data.includes(dir + "/")))
        throw Error(file + " 仍包含本机构建路径");
    }
  }
  const localLoader = join(targetDirectory, "release", "WebView2Loader.dll");
  if (windows && existsSync(localLoader))
    copyFileSync(localLoader, join(product, "WebView2Loader.dll"));
  const launcher = windows ? "start.cmd" : "start.sh";
  copyFileSync(launcher, join(product, launcher));
  copyFileSync("LICENSE", join(product, "LICENSE"));
  if (target === "linux-x64") {
    const notices = await writeNotices(
      join(product, "THIRD_PARTY_NOTICES.txt"),
    );
    if (notices.missing.length)
      throw Error("第三方许可正文缺失 " + notices.missing.join(", "));
    console.log("第三方许可清单", notices);
  }
  if (!windows) {
    copyFileSync("src-tauri/icons/icon.png", join(product, "icon.png"));
    for (const file of ["musedash-studio.desktop", "musedash-studio.xml"]) {
      copyFileSync(join("packaging/arch", file), join(product, file));
    }
  }
  const guideAssets = copyManual(product);
  const mdc = (...args) =>
    run(join(product, "mdc" + suffix), args, {
      cwd: product,
      encoding: "utf8",
    });
  checkBinaryVersion(info, await mdc("--version"));
  const environment = JSON.parse(await mdc("doctor", "--json"));
  if (!environment.ok || environment.version !== version)
    throw Error("构建机的音频环境检查未通过");
  await mdc("demo", "-o", "Orbit.mdc");
  await mdc("generate", "Orbit.mdc", "-o", "Orbit.mdm");
  await mdc("guide", "Orbit.mdc", "--level", "3", "-o", "Orbit-guide-3.ogg");
  const practiceName = "Orbit-practice.mdm";
  const plan = JSON.parse(
    await mdc(
      "practice",
      "Orbit.mdc",
      "--level",
      "3",
      "--range",
      "5",
      "9",
      "--speed",
      "75",
      "--repeats",
      "3",
      "--gap-ms",
      "750",
      "-o",
      practiceName,
      "--json",
    ),
  );
  const practice = JSON.parse(
    await mdc("check", practiceName, "--deep", "--json"),
  );
  if (
    !practice.ok ||
    Object.keys(practice.charts).join(",") !== "3" ||
    practice.charts["3"].objects !== plan.groups ||
    plan.groups !== plan.per_repeat * 3 ||
    !(Math.abs(practice.duration_seconds - 20.25) < 0.05)
  )
    throw Error("练习谱回读与选区不一致");
  const report = JSON.parse(
    await mdc("check", "Orbit.mdm", "--deep", "--json"),
  );
  if (!report.ok || Object.keys(report.charts).length !== 3)
    throw Error("示例回读失败");
  const record = {
    version,
    commit,
    target,
    build_environment: environment,
    guide_assets: guideAssets,
    example: report,
    practice,
    includes_history: process.argv.includes("--history"),
  };
  writeFileSync(
    join(product, "BUILD.json"),
    JSON.stringify(record, null, 2) + "\n",
  );
  checksums(product, guideAssets);
  const archive = join(stage, name + (windows ? ".zip" : ".tar.gz"));
  const flags = windows
    ? ["-a", "-cf"]
    : process.platform === "linux"
      ? ["--owner=0", "--group=0", "--numeric-owner", "-czf"]
      : ["-czf"];
  await run("tar", [...flags, archive, "-C", stage, name]);
  await run("tar", ["-tf", archive]);
  await git(
    "archive",
    "--format=zip",
    "-o",
    join(stage, "MuseDashCustom-src.zip"),
    commit,
  );
  // GNU Windows targets use the WebView2 loader DLL selected by Cargo.
  // Obtain it from this build's metadata, never from an unrelated SDK directory.
  if (cross) {
    const triple = "x86_64-pc-windows-gnu";
    const raw = await run("cargo", [
      "build",
      "--manifest-path",
      "src-tauri/Cargo.toml",
      "--locked",
      "--target",
      triple,
      "--release",
      "--features",
      "custom-protocol",
      "--message-format=json-render-diagnostics",
    ]);
    const messages = raw
      .trim()
      .split("\n")
      .map((line) => JSON.parse(line));
    const loader = messages.find(
      (m) =>
        m.reason === "build-script-executed" &&
        m.package_id.includes("webview2-com-sys"),
    );
    if (!loader) throw Error("未找到 WebView2Loader 的构建目录");
    const winName = "MuseDashCustom-" + version + "-windows-x64";
    const folder = join(stage, winName);
    mkdirSync(folder);
    for (const binary of ["mdc", "musedash-studio"]) {
      const compiled = messages.find(
        (m) =>
          m.reason === "compiler-artifact" &&
          m.target.name === binary &&
          m.executable,
      );
      if (!compiled) throw Error("缺少目标 " + binary);
      copyFileSync(compiled.executable, join(folder, binary + ".exe"));
    }
    copyFileSync(
      join(loader.out_dir, "x64", "WebView2Loader.dll"),
      join(folder, "WebView2Loader.dll"),
    );
    copyFileSync("start.cmd", join(folder, "start.cmd"));
    for (const sample of [
      "Orbit.mdc",
      "Orbit.mdm",
      "Orbit-guide-3.ogg",
      practiceName,
    ]) {
      copyFileSync(join(product, sample), join(folder, sample));
    }
    writeFileSync(
      join(folder, "BUILD.json"),
      JSON.stringify(
        { ...record, target: triple, example_generated_on: target },
        null,
        2,
      ) + "\n",
    );
    copyFileSync("LICENSE", join(folder, "LICENSE"));
    copyManual(folder);
    checksums(folder, guideAssets);
    await run("zip", ["-q", "-r", winName + ".zip", winName], { cwd: stage });
    await run("unzip", ["-t", winName + ".zip"], { cwd: stage });
  }
  if (record.includes_history) {
    const bundle = join(stage, "MuseDashCustom.bundle");
    await git(
      "bundle",
      "create",
      bundle,
      "HEAD",
      await git("symbolic-ref", "HEAD"),
    );
    await git("bundle", "verify", bundle);
  }
  checksums(stage);
  await clean();
  renameSync(stage, destination);
} catch (error) {
  // Only remove the private directory created by this run, never a named delivery.
  rmSync(stage, { force: true, recursive: true });
  throw error;
}
console.log("Verified " + commit + " in " + destination);
