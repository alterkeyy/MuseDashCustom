import test from "node:test";
import assert from "node:assert/strict";
import {
  mkdirSync,
  mkdtempSync,
  rmSync,
  readFileSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createHash } from "node:crypto";
import {
  releaseFlags,
  checkVersions,
  checkBinaryVersion,
  checksums,
  copyManual,
  copyExecutables,
  fileHash,
} from "./native-info.mjs";

test("a stable release cannot accept a similarly named prerelease binary", () => {
  const pkg = { name: "musedash-studio", version: "0.6.0" };
  const lock = { ...pkg, packages: { "": pkg } };
  assert.equal(checkVersions(pkg, lock, pkg, pkg), "0.6.0");
  assert.equal(checkVersions(pkg, lock, {}, pkg), "0.6.0");
  assert.throws(() =>
    checkVersions(pkg, { ...lock, version: "0.5.0" }, pkg, pkg),
  );
  assert.throws(() =>
    checkVersions(pkg, lock, pkg, { ...pkg, version: "0.6.0-alpha.1" }),
  );
  assert.throws(() => checkVersions(pkg, lock, { version: "0.6.0-old" }, pkg));
  checkBinaryVersion(pkg, "musedash-studio 0.6.0\r\n");
  for (const v of [
    "other 0.6.0",
    "musedash-studio 0.6.0-alpha.1",
    "musedash-studio 0.6.01",
  ])
    assert.throws(() => checkBinaryVersion(pkg, v));
});

test("hash streams include a partial final block and the manifest excludes itself", () => {
  const folder = mkdtempSync(join(tmpdir(), "studio-manifest-"));
  try {
    const bytes = Buffer.alloc(1024 * 1024 + 73, 0x71);
    bytes[bytes.length - 1] = 77;
    const file = join(folder, "sample.zip");
    writeFileSync(file, bytes);
    const hash = createHash("sha256").update(bytes).digest("hex");
    assert.equal(fileHash(file), hash);
    checksums(folder);
    checksums(folder);
    assert.equal(
      readFileSync(join(folder, "SHA256SUMS"), "utf8"),
      hash + "  sample.zip\n",
    );
  } finally {
    rmSync(folder, { recursive: true });
  }
});

test("the README and offline manual link to shipped files", (t) => {
  const out = mkdtempSync(join(tmpdir(), "studio-manual-"));
  t.after(() => rmSync(out, { recursive: true, force: true }));
  copyManual(out);
  for (const dir of [".", out]) {
    const body = readFileSync(join(dir, "README.md"), "utf8");
    for (const [, href] of body.matchAll(/\]\(([^)]+)\)/g)) {
      if (/^(?:https?:|#)/.test(href)) continue;
      const file = join(dir, href.split("#")[0]);
      assert.ok(readFileSync(file).length, file);
    }
  }
});

test("portable guide ships only reviewed relative screenshots and hashes their exact paths", () => {
  const root = mkdtempSync(join(tmpdir(), "studio-guide-"));
  try {
    const docs = join(root, "docs"),
      out = join(root, "out");
    mkdirSync(join(docs, "images", "studio-06"), { recursive: true });
    mkdirSync(out);
    const guide = join(docs, "NATIVE.md");
    const photo = "images/studio-06/practice.png";
    writeFileSync(
      guide,
      "[A](" + photo + ") [B](" + photo + ") [remote](https://example.org)",
    );
    writeFileSync(join(docs, "COMPATIBILITY.md"), "format");
    writeFileSync(join(docs, photo), "synthetic");
    writeFileSync(join(docs, "images", "studio-06", "private.png"), "no");
    const images = copyManual(out, docs);
    assert.deepEqual(images, [photo]);
    checksums(out, images);
    const list = readFileSync(join(out, "SHA256SUMS"), "utf8");
    assert.ok(list.includes(fileHash(join(docs, photo)) + "  " + photo + "\n"));
    assert.ok(!list.includes("private.png"));
    assert.throws(() =>
      readFileSync(join(out, "images", "studio-06", "private.png")),
    );
    for (const invalid of [
      "images/../secret.png",
      "images/studio-06/note.txt",
      "images/studio-06/missing.png",
    ]) {
      writeFileSync(guide, "[wrong](" + invalid + ")");
      assert.throws(() => copyManual(out, docs));
    }
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
});

test(
  "Linux launcher preserves the caller's working directory and exact argument list",
  { skip: process.platform !== "linux" },
  async () => {
    const { execFile } = await import("node:child_process");
    const { promisify } = await import("node:util");
    const root = mkdtempSync(join(tmpdir(), "studio-launch-"));
    try {
      const product = join(root, "带 空格");
      mkdirSync(product);
      writeFileSync(join(product, "start.sh"), readFileSync("start.sh"), {
        mode: 0o755,
      });
      writeFileSync(
        join(product, "musedash-studio"),
        '#!/bin/sh\nprintf \'%s\\n\' "$PWD" "$@"\n',
        { mode: 0o755 },
      );
      const args = ["--", "曲目 1.mdc", "--name.mdm", "a $b & c.mov"];
      const { stdout: output } = await promisify(execFile)(
        join(product, "start.sh"),
        args,
        {
          cwd: root,
          encoding: "utf8",
        },
      );
      assert.deepEqual(output.trimEnd().split("\n"), [root, ...args]);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  },
);

test("remap build paths without splitting encoded compiler arguments", () => {
  const base = [
    "--remap-path-prefix=/tmp/user=/build",
    "--remap-path-prefix=/tmp/user/a b=/src",
  ];
  for (const env of [
    { RUSTFLAGS: "-C opt-level=3" },
    { CARGO_ENCODED_RUSTFLAGS: "-C\x1fopt-level=3", RUSTFLAGS: "ignored" },
  ])
    assert.deepEqual(
      releaseFlags(env, "/tmp/user", "/tmp/user/a b").split("\x1f"),
      ["-C", "opt-level=3", ...base],
    );
  assert.throws(() => releaseFlags({}, "/tmp", "bad\x1fpath"));
});

test("stage both programs and reject embedded host paths in either one", (t) => {
  const src = mkdtempSync(join(tmpdir(), "studio-stage-"));
  t.after(() => rmSync(src, { recursive: true, force: true }));
  const out = join(src, "out");
  mkdirSync(out);
  const programs = ["mdc", "musedash-studio"];
  for (const file of programs) writeFileSync(join(src, file), file);
  const publish = () => copyExecutables(src, out, "", [src]);
  publish();
  for (const file of programs) {
    assert.equal(readFileSync(join(out, file), "utf8"), file);
    writeFileSync(join(src, file), "\0" + src + "/a.rs");
    assert.throws(publish, /本机构建路径/);
    writeFileSync(join(src, file), file);
  }
});
