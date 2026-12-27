// Release inputs and integrity utilities. Do not load or execute a binary from
// a downloaded handoff. The release builder passes its own local CLI output.
import { execFile } from "node:child_process";
import { promisify } from "node:util";
import { createHash } from "node:crypto";
import {
  closeSync,
  copyFileSync,
  lstatSync,
  mkdirSync,
  openSync,
  readFileSync,
  readSync,
  readdirSync,
  writeFileSync,
} from "node:fs";
import { resolve, join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

// Cargo accepts unit separators so a workspace path may contain spaces.
// The later, more specific mapping wins when the checkout is under HOME.
export function releaseFlags(env, home, checkout) {
  const flags = env.CARGO_ENCODED_RUSTFLAGS
    ? env.CARGO_ENCODED_RUSTFLAGS.split("\x1f")
    : (env.RUSTFLAGS || "").split(" ").filter(Boolean);
  for (const [dir, name] of [
    [home, "/build"],
    [checkout, "/src"],
  ]) {
    if (!dir || dir.includes("\x1f")) throw Error("构建目录无法映射");
    flags.push("--remap-path-prefix=" + dir + "=" + name);
  }
  return flags.join("\x1f");
}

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

export function copyExecutables(source, product, suffix, forbidden) {
  for (const program of ["musedash-studio", "mdc"]) {
    const file = program + suffix;
    const input = join(source, file);
    if (forbidden.length) {
      const data = readFileSync(input);
      if (forbidden.some((dir) => data.includes(dir + "/")))
        throw Error(file + " 仍包含本机构建路径");
    }
    copyFileSync(input, join(product, file));
  }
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

// Ship just the screenshots linked by the offline manual. Never collect a
// whole directory that may contain developer captures or private filenames.
const screen = /^images\/studio-[0-9]+\/[a-z0-9-]+\.png$/;
export function copyManual(destination, docs = "docs") {
  const source = join(docs, "NATIVE.md");
  const body = readFileSync(source, "utf8");
  const images = [
    ...new Set([...body.matchAll(/\]\((images\/[^)]+)\)/g)].map((m) => m[1])),
  ].sort();
  for (const image of images) {
    if (!screen.test(image)) throw Error("无效的手册插图路径 " + image);
    for (const part of ["images", dirname(image)]) {
      if (!lstatSync(join(docs, part)).isDirectory())
        throw Error("手册插图目录无效");
    }
    const info = lstatSync(join(docs, image));
    if (!info.isFile() || info.size > 5 * 1024 * 1024)
      throw Error("无效的手册插图 " + image);
    mkdirSync(join(destination, dirname(image)), { recursive: true });
    copyFileSync(join(docs, image), join(destination, image));
  }
  copyFileSync(source, join(destination, "README.md"));
  copyFileSync(
    join(docs, "COMPATIBILITY.md"),
    join(destination, "COMPATIBILITY.md"),
  );
  return images;
}

export function checksums(path, images = []) {
  const entries = readdirSync(path, { withFileTypes: true })
    .filter((e) => e.isFile() && e.name !== "SHA256SUMS")
    .map((e) => e.name);
  for (const image of images) {
    if (!screen.test(image) || !lstatSync(join(path, image)).isFile())
      throw Error("校验清单中的插图路径无效");
    entries.push(image);
  }
  entries.sort();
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
