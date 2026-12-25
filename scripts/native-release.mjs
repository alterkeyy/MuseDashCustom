// Build and verify an offline handoff from a clean checkout. No publishing.
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  renameSync,
  writeFileSync,
} from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import process from "node:process";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
process.chdir(root);
const git = (...args) => execFileSync("git", args, { encoding: "utf8" }).trim();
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
const commit = git("rev-parse", "HEAD");
const { version } = JSON.parse(readFileSync("package.json", "utf8"));
const windows = process.platform === "win32";
const target = process.platform + "-" + process.arch;
const name = "MuseDashCustom-" + version + "-" + target;
const destination = resolve(
  process.argv.slice(2).find((v) => !flagsAllowed.includes(v)) ||
    join("dist", name),
);
const clean = () => {
  if (
    git("status", "--porcelain") !== "" ||
    git("rev-parse", "HEAD") !== commit
  )
    throw Error("请从同一干净提交构建");
  if (existsSync(destination)) throw Error("目录已存在，请指定新的交付目录");
};
clean();
execFileSync(
  process.execPath,
  ["node_modules/@tauri-apps/cli/tauri.js", "build", "--no-bundle"],
  { stdio: "inherit" },
);
clean();
mkdirSync(dirname(destination), { recursive: true });
const stage = mkdtempSync(join(dirname(destination), ".studio-"));
const product = join(stage, name);
mkdirSync(product);
const suffix = windows ? ".exe" : "";
for (const binary of ["musedash-studio", "mdc"]) {
  const file = binary + suffix;
  copyFileSync(
    join("src-tauri", "target", "release", file),
    join(product, file),
  );
}
const localLoader = join(
  "src-tauri",
  "target",
  "release",
  "WebView2Loader.dll",
);
if (windows && existsSync(localLoader))
  copyFileSync(localLoader, join(product, "WebView2Loader.dll"));
const launcher = windows ? "start.cmd" : "start.sh";
copyFileSync(launcher, join(product, launcher));
copyFileSync("docs/NATIVE.md", join(product, "README.md"));
const mdc = (...args) =>
  execFileSync(join(product, "mdc" + suffix), args, {
    cwd: product,
    encoding: "utf8",
  });
if (!mdc("--version").includes(version)) throw Error("Rust 与前端版本不一致");
mdc("demo", "-o", "Orbit.mdc");
mdc("generate", "Orbit.mdc", "-o", "Orbit.mdm");
mdc("guide", "Orbit.mdc", "--level", "3", "-o", "Orbit-guide-3.ogg");
const report = JSON.parse(mdc("check", "Orbit.mdm", "--deep", "--json"));
if (!report.ok || Object.keys(report.charts).length !== 3)
  throw Error("示例回读失败");
const record = {
  version,
  commit,
  target,
  example: report,
  includes_history: process.argv.includes("--history"),
};
writeFileSync(
  join(product, "BUILD.json"),
  JSON.stringify(record, null, 2) + "\n",
);
function checksums(path) {
  const entries = readdirSync(path, { withFileTypes: true })
    .filter((e) => e.isFile())
    .map((e) => e.name)
    .sort();
  const lines = entries.map(
    (file) =>
      createHash("sha256")
        .update(readFileSync(join(path, file)))
        .digest("hex") +
      "  " +
      file,
  );
  writeFileSync(join(path, "SHA256SUMS"), lines.join("\n") + "\n");
}
checksums(product);
const archive = join(stage, name + (windows ? ".zip" : ".tar.gz"));
const flags = windows ? ["-a", "-cf"] : ["-czf"];
execFileSync("tar", [...flags, archive, "-C", stage, name]);
execFileSync("tar", ["-tf", archive]);
git(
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
  const raw = execFileSync(
    "cargo",
    [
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
    ],
    {
      encoding: "utf8",
      maxBuffer: 16 * 1024 * 1024,
      stdio: ["ignore", "pipe", "inherit"],
    },
  );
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
    "README.md",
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
  checksums(folder);
  execFileSync("zip", ["-q", "-r", winName + ".zip", winName], { cwd: stage });
  execFileSync("unzip", ["-t", winName + ".zip"], { cwd: stage });
}
if (record.includes_history) {
  const bundle = join(stage, "MuseDashCustom.bundle");
  git("bundle", "create", bundle, "HEAD", git("symbolic-ref", "HEAD"));
  git("bundle", "verify", bundle);
}
checksums(stage);
clean();
renameSync(stage, destination);
console.log("Verified " + commit + " in " + destination);
