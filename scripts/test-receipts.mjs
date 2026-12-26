// Only synthetic media in the isolated home is changed during recheck tests.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFileSync, existsSync, readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    folder,
    cli,
    send,
    js,
    text,
    value,
    click,
    chooseFile,
    present,
    until,
    screenshot,
  }) => {
    const path = join(folder, "single.mdm"),
      other = join(folder, "practice.mdm"),
      pack = join(folder, "two.mdp");
    const recent = ".status button.recent",
      run = '[data-action="recheck"]',
      another = '[data-action="verify-another"]',
      close = '.modal [aria-label="关闭"]';
    const digest = (file) =>
      createHash("sha256").update(readFileSync(file)).digest("hex");
    const read = (selector) =>
      js("return document.querySelector(arguments[0])?.value", selector);
    const state = async (label) =>
      until(
        () =>
          present(
            '.modal:not([inert]) .archive-lead[data-state="' + label + '"]',
          ),
        label + " report",
      );
    const sha = () => read('[aria-label="SHA-256"]');
    const preview = async () => {
      await click(".archive-detail .trial-audio button");
      await until(
        () =>
          js(
            'const a=document.querySelector(".archive-detail audio");return a&&!a.paused&&a.currentTime>0.06',
          ),
        "play exact demo.ogg",
      );
    };
    assert.ok(!(await present(recent)));
    await value("[role=tabpanel]:not([hidden]) input", "Studio Draft");
    await until(() => present(".commandbar .dot"), "unsaved title");
    await click(".commandbar .primary");
    await until(() => present(".report"), "export preflight");
    await chooseFile(".modal footer .primary", path);
    await until(
      async () => existsSync(path) && (await present(recent)),
      "recorded output",
    );
    const original = readFileSync(path);
    await click(recent);
    await state("saved");
    assert.equal(await read('[aria-label="文件路径"]'), path);
    assert.ok(!(await present('[aria-label="SHA-256"]')));
    assert.equal(
      await js(
        'return document.querySelectorAll(".archive-totals tbody tr").length',
      ),
      3,
    );
    await click(run);
    await state("verified");
    assert.equal(await sha(), digest(path));
    await preview();
    await screenshot("single-report");
    await click(close);
    execFileSync(cli, [
      "practice",
      path,
      "--level",
      "3",
      "--range",
      "3",
      "9",
      "--speed",
      "75",
      "--repeats",
      "2",
      "-o",
      other,
    ]);
    execFileSync(cli, [
      "pack",
      path,
      other,
      "-o",
      pack,
      "--title",
      "Practice Set",
    ]);
    const packDigest = digest(pack);
    await click(".commandbar .text");
    await chooseFile('[data-tool="verify"]', pack);
    await state("verified");
    assert.equal(await sha(), packDigest);
    await click(".hash-check summary");
    await value(".hash-check input", packDigest.toUpperCase());
    assert.match(await text(".hash-check p"), /一致/);
    await value(".hash-check input", digest(path));
    assert.match(await text(".hash-check p"), /不同/);
    await value(".hash-check input", "0000");
    assert.match(await text(".hash-check p"), /64/);
    await click(".hash-check summary");
    const select = '[aria-label="曲包内曲目"]';
    await value(select, 1);
    assert.match(await text(".archive-meta"), /90 BPM/);
    assert.equal(
      await js(
        'return document.querySelectorAll(".archive-totals tbody tr").length',
      ),
      1,
    );
    await preview();
    await screenshot("pack-report");
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    assert.ok(
      await js(`
    const root=document.querySelector(".archive-layout"),box=document.querySelector(".archive-scroll");
    return root.clientWidth+1>=root.scrollWidth&&box.clientWidth+1>=box.scrollWidth&&
      document.querySelector(".archive-detail footer").getBoundingClientRect().bottom<=innerHeight;
  `),
      "compact history",
    );
    await screenshot("pack-report-small");
    await value(select, 0);
    assert.ok(!(await present(".archive-detail audio[src]")));
    await chooseFile(another, null);
    assert.equal(await sha(), packDigest);
    await click(".archive-layout nav button:nth-child(2)");
    assert.equal(await sha(), digest(path));
    copyFileSync(other, path);
    await click(".archive-detail .trial-audio button");
    await until(
      () => js('return document.body.innerText.includes("选曲试听已变化")'),
      "refuse mismatched preview",
    );
    await state("error");
    assert.ok(!(await present('[aria-label="SHA-256"]')));
    await click(run);
    await until(
      async () => (await sha()) === digest(other),
      "replace old checksum",
    );
    assert.match(await text(".archive-issue"), /上次校验/);
    writeFileSync(path, "not a zip");
    await click(run);
    await state("error");
    assert.ok(
      !(await present(
        '[aria-label="SHA-256"],.archive-totals,.archive-detail audio',
      )),
    );
    await screenshot("failed-report");
    writeFileSync(path, original);
    await click(run);
    await state("verified");
    assert.equal(await sha(), digest(path));
    await click('[data-action="open-archive"]');
    await until(
      () => present('.modal[data-panel="discard"]'),
      "preserve unsaved project",
    );
    await click(".modal footer button");
    assert.equal(await text("h1"), "Studio Draft");
    assert.ok(await present(".commandbar .dot"));
    await click(recent);
    await until(
      () => present('[data-action="forget-receipts"]'),
      "open history from compact status bar",
    );
    await click('[data-action="forget-receipts"]');
    await until(async () => !(await present(recent)), "forget receipts");
    assert.equal(digest(pack), packDigest);
    assert.deepEqual(readFileSync(path), original);
    assert.ok(await present(".commandbar .dot"));
    console.log(
      "Saved vs checked, exact hashes, album selection, bound preview, external changes, retry, clear and dirty guard OK",
    );
  },
);
