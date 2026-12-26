// Release inputs and integrity utilities. Do not load or execute a binary from
// a downloaded handoff. The release builder passes its own local CLI output.
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { createHash } from "node:crypto";
import {
  closeSync,
  openSync,
  readFileSync,
  readSync,
  readdirSync,
  writeFileSync,
} from "node:fs";
import { resolve, join } from "node:path";
import { fileURLToPath } from "node:url";

export function checkVersions(pkg, lock, tauri, cargo) {
  const version = pkg.version;
  if (
    !version ||
    !pkg.name ||
    !cargo ||
    pkg.name !== cargo.name ||
    lock.name !== pkg.name ||
    lock.packages?.[""]?.name !== pkg.name
  )
    throw Error("项目名称或版本清单不完整");
  const versions = [
    lock.version,
    lock.packages[""].version,
    // This project intentionally inherits the package version from Cargo.
    tauri.version ?? cargo.version,
    cargo.version,
  ];
  if (!versions.every((item) => item === version))
    throw Error("前端、依赖锁、Tauri 与 Rust 版本必须完全一致");
  return version;
}

export async function nativeInfo() {
  const json = (path) => JSON.parse(readFileSync(path, "utf8"));
  const pkg = json("package.json");
  const { stdout } = await promisify(execFile)(
    "cargo",
    [
      "metadata",
      "--no-deps",
      "--format-version=1",
      "--locked",
      "--manifest-path",
      "src-tauri/Cargo.toml",
    ],
    { encoding: "utf8" },
  );
  const metadata = JSON.parse(stdout);
  const version = checkVersions(
    pkg,
    json("package-lock.json"),
    json("src-tauri/tauri.conf.json"),
    metadata.packages.find((p) => p.name === pkg.name),
  );
  return {
    version,
    name: pkg.name,
    targetDirectory: metadata.target_directory,
  };
}

export function checkBinaryVersion(info, output) {
  if (output.trim() !== info.name + " " + info.version)
    throw Error("命令行版本不匹配，请检查实际构建产物");
}

export function fileHash(path) {
  const fd = openSync(path, "r");
  try {
    const sha = createHash("sha256");
    const buffer = Buffer.alloc(256 * 1024);
    let count;
    while ((count = readSync(fd, buffer)) > 0)
      sha.update(buffer.subarray(0, count));
    return sha.digest("hex");
  } finally {
    closeSync(fd);
  }
}

export function checksums(path) {
  const entries = readdirSync(path, { withFileTypes: true })
    .filter((e) => e.isFile() && e.name !== "SHA256SUMS")
    .map((e) => e.name)
    .sort();
  const lines = entries.map((file) => fileHash(join(path, file)) + "  " + file);
  writeFileSync(join(path, "SHA256SUMS"), lines.join("\n") + "\n");
}

if (
  process.argv[1] &&
  fileURLToPath(import.meta.url) === resolve(process.argv[1])
) {
  const { name, version } = await nativeInfo();
  console.log(name + " " + version);
}
