// Generate notices from the local, locked release inputs. Never use registry
// download URLs from lockfiles: these can point at private mirrors.
import { createHash } from "node:crypto";
import { execFile } from "node:child_process";
import { lstatSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const root = fileURLToPath(new URL("../", import.meta.url));
const legal =
  /^(?:licen[cs]e|unlicense|copying|copyright(?:notice)?|notices?)(?:[._-][a-z0-9._-]+)?$/i;
const json = (file) => JSON.parse(readFileSync(file, "utf8"));

// Some workspace members omit the repository LICENSE from the crate archive.
// Never reuse a notice for a different crate version, commit or SPDX choice.
const noticeDir = join(root, "scripts", "notices");
const supplements = json(join(noticeDir, "crates.json"));
function supplement(pkg) {
  const id = pkg.name + "@" + pkg.version;
  const entry = supplements[id];
  if (!entry) return;
  if (
    pkg.spdx !== entry.spdx ||
    json(join(pkg.dir, ".cargo_vcs_info.json")).git.sha1 !== entry.commit ||
    !(entry.reference ?? entry.source).includes(
      "/blob/" + entry.commit + "/",
    ) ||
    !/^[a-zA-Z0-9.-]+\.txt$/.test(entry.file)
  )
    throw Error("附加许可与 crate 来源不一致 " + id);
  const file = join(noticeDir, entry.file);
  if (!lstatSync(file).isFile()) throw Error("附加许可文件无效 " + id);
  const text = readFileSync(file, "utf8").replaceAll("\r\n", "\n");
  if (createHash("sha256").update(text).digest("hex") !== entry.sha256)
    throw Error("附加许可摘要不匹配 " + id);
  return {
    name: entry.file,
    text: text.trim(),
    source: entry.source,
    reference: entry.reference,
  };
}

function licenses(dir) {
  const result = [];
  for (const name of readdirSync(dir)
    .filter((name) => legal.test(name))
    .sort()) {
    const file = join(dir, name);
    // Neither follow links outside the package nor package arbitrary assets.
    if (!lstatSync(file).isFile()) continue;
    const text = readFileSync(file, "utf8").replaceAll("\r\n", "\n").trim();
    if (text) result.push({ name, text });
  }
  return result;
}

function installed(rootDir, key, version) {
  const parts = key.split("/");
  if (
    !/^(?:node_modules\/(?:@[\w.-]+\/)?[\w.-]+\/)+$/.test(key + "/") ||
    parts.some((part) => part === "." || part === "..")
  )
    throw Error("无效的 npm 锁文件路径");
  let dir = rootDir;
  for (const part of parts) {
    dir = join(dir, part);
    if (!lstatSync(dir).isDirectory()) throw Error("请先执行 npm ci");
  }
  const file = join(dir, "package.json");
  if (!lstatSync(file).isFile()) throw Error("无效的 npm 依赖清单");
  const pkg = json(file);
  if (pkg.version !== version || pkg.name !== key.split("node_modules/").at(-1))
    throw Error("npm 实际依赖与锁文件不一致，请重新执行 npm ci");
  return { dir, name: pkg.name, version, spdx: pkg.license, kind: "npm" };
}

export function renderNotices(rootDir, lock, metadata) {
  const packages = [];
  for (const [key, pkg] of Object.entries(lock.packages)) {
    if (key && !pkg.dev) packages.push(installed(rootDir, key, pkg.version));
  }
  const npm = packages.length;
  for (const pkg of metadata.packages) {
    if (pkg.id === metadata.resolve.root) continue;
    if (pkg.source !== "registry+https://github.com/rust-lang/crates.io-index")
      throw Error("发现非 crates.io 依赖，请确认许可来源");
    packages.push({
      dir: dirname(pkg.manifest_path),
      kind: "cargo",
      name: pkg.name,
      version: pkg.version,
      // Older crates use slash as a legacy spelling of OR.
      spdx: pkg.license?.replace(/\s*\/\s*/g, " OR "),
    });
  }
  if (!npm || packages.length === npm) throw Error("第三方依赖清单为空");
  const indexes = new Map();
  const missing = [];
  const lines = [
    "MuseDashCustom Studio · Third-party notices · Linux x86-64",
    "Includes npm production dependencies and the Cargo graph for the Linux build.",
    "Licenses belong to their respective authors. Identical texts are listed once.",
    "",
  ];
  const label = (p) => p.kind + " " + p.name + "@" + p.version;
  packages.sort((a, b) =>
    label(a) < label(b) ? -1 : label(a) > label(b) ? 1 : 0,
  );
  for (const pkg of packages) {
    const { kind, name, version, dir, spdx } = pkg;
    if (typeof spdx !== "string" || !spdx || /[\r\n]/.test(spdx))
      throw Error("未声明 SPDX 许可证 " + label(pkg));
    const source =
      kind === "cargo"
        ? "https://crates.io/crates/" + name + "/" + version
        : "https://www.npmjs.com/package/" + name + "/v/" + version;
    lines.push(label(pkg), "SPDX: " + spdx, "Source: " + source);
    const files = licenses(dir);
    if (!files.length && kind === "cargo") {
      const extra = supplement(pkg);
      if (extra) {
        if (extra.reference)
          lines.push("License reference: " + extra.reference);
        lines.push("License text: " + extra.source);
        files.push(extra);
      }
    }
    if (!files.length) {
      missing.push(label(pkg));
      lines.push(
        "No license text in the installed package root. See source above.",
      );
    }
    for (const file of files) {
      if (!indexes.has(file.text)) indexes.set(file.text, indexes.size + 1);
      lines.push(file.name + " [" + indexes.get(file.text) + "]");
    }
    lines.push("");
  }
  for (const [text, index] of indexes)
    lines.push("===== [" + index + "] =====", text, "");
  const body = lines.join("\n");
  if (
    body.includes(rootDir) ||
    /\/(?:home|Users|tmp|root|var)\/|[a-z]:\\|file:\/\//i.test(body)
  )
    throw Error("第三方声明包含本地路径，已停止写入");
  return { body, summary: { npm, cargo: packages.length - npm, missing } };
}

export async function writeNotices(destinationFile) {
  const { stdout } = await promisify(execFile)(
    "cargo",
    [
      "metadata",
      "--offline",
      "--locked",
      "--format-version",
      "1",
      "--features",
      "custom-protocol",
      "--filter-platform",
      "x86_64-unknown-linux-gnu",
      "--manifest-path",
      "src-tauri/Cargo.toml",
    ],
    { cwd: root, encoding: "utf8", maxBuffer: 32 * 1024 * 1024 },
  );
  const { body, summary } = renderNotices(
    root,
    json(join(root, "package-lock.json")),
    JSON.parse(stdout),
  );
  writeFileSync(destinationFile, body, { flag: "wx" });
  return summary;
}
