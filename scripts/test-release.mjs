import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createHash } from "node:crypto";
import {
  checkVersions,
  checkBinaryVersion,
  checksums,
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
