// Private Studio test folder only, including every generated input and output.
import { withStudio } from "./webkit-driver.mjs";
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readFileSync,
  writeFileSync,
} from "node:fs";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { join } from "node:path";

await withStudio(
  async ({
    folder,
    cli,
    send,
    js,
    click,
    until,
    present,
    text,
    chooseFile,
    screenshot,
  }) => {
    const path = (name) => join(folder, name);
    const demo = path("sample.mdc"),
      intro = path("intro.ogg"),
      broken = path("broken.mdc"),
      outro = path("outro.ogg");
    const first = path("output-a"),
      last = path("output-b");
    mkdirSync(first);
    mkdirSync(last);
    execFileSync(cli, ["demo", "-o", demo]);
    execFileSync("python3", [
      "-c",
      `
from zipfile import ZipFile
from pathlib import Path
import sys
with ZipFile(sys.argv[1]) as z:
    Path(sys.argv[2]).write_bytes(z.read("music.ogg"))
`,
      demo,
      intro,
    ]);
    copyFileSync(intro, outro);
    writeFileSync(broken, "invalid", { flag: "wx" });
    writeFileSync(join(last, "outro.mdm"), "another file", { flag: "wx" });
    const tool = async (name) => {
      await click(".commandbar .text");
      const selector = '[data-tool="' + name + '"]';
      await until(() => present(selector), name);
      await click(selector);
    };
    const add = '[data-action="batch-add"]';
    const destination = '[data-action="folder"]';
    const action = (name) => '[data-action="' + name + '"]';
    const results = ".modal[data-panel=batch]:not([inert])";
    const rows = async () =>
      js(
        "return Array.from(document.querySelectorAll('.batch-row'),r=>r.dataset.result)",
      );
    const shown = async (expected) => {
      await until(
        async () =>
          (await present(results)) &&
          !(await present(".busy")) &&
          (await rows()).join() === expected.join(),
        "batch " + expected.join(),
      );
    };
    await tool("batch");
    await until(() => present(add), "batch setup");
    await chooseFile(add, null);
    await until(() => present(".modal:not([inert]) " + add), "cancel add");
    for (const file of [intro, broken, outro]) {
      await chooseFile(add, file);
      await until(
        async () =>
          (await text(".batch-list")).includes(file.split("/").at(-1)),
        "add " + file.split("/").at(-1),
      );
    }
    await chooseFile(destination, first);
    await until(
      async () => (await text(destination)).includes("output-a"),
      "first directory",
    );
    await click('[aria-label="采用当前编排"]');
    await screenshot("batch-start");
    await click(action("batch-start"));
    await until(() => present(action("finish-batch")), "first track progress");
    await click(action("finish-batch"));
    await shown(["done", "pending", "pending"]);
    const success = join(first, "intro.mdm");
    const previous = readFileSync(success);
    await click('[data-retry="1"]');
    await shown(["done", "failed", "pending"]);
    await screenshot("batch-retry");
    await click('[aria-label="关闭"]');
    await tool("previous");
    await shown(["done", "failed", "pending"]);
    await click('[data-retry="2"]');
    await until(() => present(".busy .job-name"), "cancellable last track");
    await click(action("cancel"));
    await shown(["done", "failed", "pending"]);
    assert.ok(!existsSync(join(first, "outro.mdm")));
    copyFileSync(demo, broken);
    await chooseFile(destination, last);
    await until(
      async () => (await text(destination)).includes("output-b"),
      "retry directory",
    );
    await click('[aria-label="同名自动编号"]');
    await click(action("retry-all"));
    await shown(["done", "done", "done"]);
    assert.deepEqual(previous, readFileSync(success));
    assert.equal(readFileSync(join(last, "outro.mdm"), "utf8"), "another file");
    assert.ok(existsSync(join(last, "outro (2).mdm")));
    assert.ok(existsSync(join(last, "broken.mdm")));
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    await screenshot("batch-done");
    await click(action("pack-batch"));
    await until(() => present(".modal[data-panel=pack]"), "pack batch");
    assert.equal(
      await js(
        "return document.querySelectorAll('.modal .list button').length",
      ),
      3,
    );
    const pack = path("batch.mdp");
    await chooseFile(".modal footer .primary", pack);
    await until(
      async () => existsSync(pack) && !(await present(".busy")),
      "write MDP",
    );
    const report = JSON.parse(
      execFileSync(cli, ["check", pack, "--deep", "--json"]),
    );
    assert.equal(report.albums.length, 3);
    await tool("previous");
    await click(action("forget"));
    await until(async () => !(await present(".modal")), "forget list");
    assert.ok(!(await present(".commandbar .dot")));
    assert.deepEqual(previous, readFileSync(success));
    console.log(
      "Batch pause, partial retry, cancellation, alternate folder, numbering, packing and forget OK",
    );
  },
);
