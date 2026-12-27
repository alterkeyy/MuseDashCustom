import test from "node:test";
import assert from "node:assert/strict";
import {
  mkdirSync,
  mkdtempSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { renderNotices } from "./native-notices.mjs";

// Synthetic installed packages keep this suite offline, even before cargo fetch.
function fixture(t) {
  const root = mkdtempSync(join(tmpdir(), "mdc-licenses-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  const key = "node_modules/@demo/icons";
  const npm = join(root, key);
  const cargo = join(root, "crate");
  mkdirSync(npm, { recursive: true });
  mkdirSync(cargo);
  writeFileSync(
    join(npm, "package.json"),
    JSON.stringify({ name: "@demo/icons", version: "1.0.0", license: "MIT" }),
  );
  writeFileSync(join(npm, "LICENSE.md"), "Notice for icons\r\n");
  const lock = {
    packages: {
      "": {},
      [key]: { version: "1.0.0", resolved: "https://private.invalid/" },
      "node_modules/dev": { dev: true },
    },
  };
  const metadata = {
    resolve: { root: "studio" },
    packages: [
      { id: "studio" },
      {
        id: "backend",
        source: "registry+https://github.com/rust-lang/crates.io-index",
        name: "sample",
        version: "1.2.3",
        license: "MIT/Apache-2.0",
        manifest_path: join(cargo, "Cargo.toml"),
      },
    ],
  };
  return {
    root,
    lock,
    key,
    cargo,
    npm,
    metadata,
    render: () => renderNotices(root, lock, metadata),
  };
}

test("indexes notices once, with deterministic, public package references", (t) => {
  const { root, cargo, render, metadata } = fixture(t);
  writeFileSync(join(cargo, "LICENSE-MIT"), "Notice for icons\n");
  writeFileSync(join(cargo, "COPYING"), "Additional terms");
  writeFileSync(join(cargo, "README.md"), root);
  const { body, summary } = render();
  assert.deepEqual(summary, { npm: 1, cargo: 1, missing: [] });
  assert.ok(body.includes("https://www.npmjs.com/package/@demo/icons/v/1.0.0"));
  assert.ok(body.includes("https://crates.io/crates/sample/1.2.3"));
  assert.ok(body.includes("SPDX: MIT OR Apache-2.0"));
  assert.ok(body.includes("Additional terms"));
  assert.equal(body.split("Notice for icons").length, 2);
  assert.ok(!body.includes(root) && !body.includes("private.invalid"));
  metadata.packages.reverse();
  assert.equal(render().body, body);
});

test("reports absent license texts and never follows license symlinks", (t) => {
  const { root, cargo, render } = fixture(t);
  if (process.platform !== "win32") {
    writeFileSync(join(root, "outside"), "do not include");
    symlinkSync(join(root, "outside"), join(cargo, "LICENSE"));
  }
  const { summary, body } = render();
  assert.deepEqual(summary.missing, ["cargo sample@1.2.3"]);
  assert.ok(!body.includes("do not include"));
  assert.ok(body.includes("No license text"));
  assert.ok(body.includes("https://crates.io/crates/sample/1.2.3"));
});

test("rejects stale installs, traversal and local paths in generated notices", (t) => {
  const { lock, key, render, npm, root } = fixture(t);
  lock.packages[key].version = "2.0.0";
  assert.throws(render, /锁文件不一致/);
  lock.packages[key].version = "1.0.0";
  lock.packages["node_modules/.."] = {};
  assert.throws(render, /锁文件路径/);
  delete lock.packages["node_modules/.."];
  writeFileSync(join(npm, "NOTICE"), root);
  assert.throws(render, /本地路径/);
});

test("supplemental notices apply only to the verified source revision", (t) => {
  const { cargo, metadata, render } = fixture(t);
  const crate = metadata.packages[1];
  Object.assign(crate, {
    name: "dasp_sample",
    version: "0.11.0",
    license: "MIT OR Apache-2.0",
  });
  const vcs = join(cargo, ".cargo_vcs_info.json");
  const commit = "97c3bb9b2363c0b46ac1633858bf1054fd02a980";
  writeFileSync(vcs, JSON.stringify({ git: { sha1: commit } }));
  const { body, summary } = render();
  assert.deepEqual(summary.missing, []);
  assert.ok(body.includes("/blob/" + commit + "/LICENSE-MIT"));
  assert.ok(body.includes("The MIT License (MIT)"));
  crate.license = "Apache-2.0";
  assert.throws(render, /来源不一致/);
  crate.license = "MIT OR Apache-2.0";
  writeFileSync(vcs, JSON.stringify({ git: { sha1: "other" } }));
  assert.throws(render, /来源不一致/);
  crate.version = "0.11.1";
  assert.deepEqual(render().summary.missing, ["cargo dasp_sample@0.11.1"]);
});
