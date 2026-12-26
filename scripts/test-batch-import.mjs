import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync, mkdirSync, statSync } from "node:fs";
import { basename, join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";
import { multiTrack } from "./media-fixtures.mjs";

await withStudio(
  async ({
    folder,
    cli,
    click,
    present,
    text,
    js,
    until,
    screenshot,
    chooseFile,
    value,
    send,
  }) => {
    const { movie, demo } = multiTrack(folder, cli);
    const path = join(folder, "matched");
    mkdirSync(path);
    const add = '[data-action="batch-add"]';
    const start = '[data-action="batch-start"]';
    const choose = '[data-action="folder"]';
    const adjust = '[data-adjust="0"]';
    const apply = '[data-action="import"]';
    const gain = '[aria-label="批量匹配响度"]';
    const rows = async (status) => {
      await until(
        async () =>
          !(await present(".busy")) &&
          (await js(
            "return Array.from(document.querySelectorAll('.batch-row'),r=>r.dataset.result).join()",
          )) === status,
        "queue state " + status,
      );
    };
    await click(".commandbar .text");
    await until(() => present('[data-tool="batch"]'), "open queue");
    await click('[data-tool="batch"]');
    for (const item of [movie, demo]) {
      await chooseFile(add, item);
      await until(
        async () => (await text(".batch-list")).includes(basename(item)),
        "add media",
      );
    }
    await chooseFile(choose, path);
    await until(
      async () => (await text(choose)).includes("matched"),
      "folder selected",
    );
    assert.ok(
      !(await js("return document.querySelector(arguments[0]).checked", gain)),
    );
    await click(gain);
    const target = ".batch-match input[type=number]";
    await value(target, -8);
    await until(() => present(start + ":disabled"), "reject invalid target");
    await value(target, -20);
    await until(() => present(start + ":enabled"), "allow manual target");
    await screenshot("match-batch");
    await click(start);
    await rows("failed,done");
    assert.ok(!(await present('[data-adjust="1"]')));
    assert.match(await text(".batch-summary"), /-20 LUFS/);
    const prior = await text(".batch-gain");
    assert.match(prior, /LUFS/);
    const completed = join(path, "base.mdm");
    const bytes = readFileSync(completed),
      stamp = statSync(completed).mtimeMs;
    await click(adjust);
    await until(() => present(apply), "retry import form");
    assert.ok(!(await present('[aria-label="分析音源"]')));
    assert.match(await text(".import-problem"), /静音/);
    const clip = ".import-fields input[max='1200']",
      bpm = ".import-fields input[max='300']";
    await value(clip, 6);
    await value(bpm, 125);
    // Keep the first (silent) track for one more failed attempt.
    await click(apply);
    await rows("failed,done");
    await click(adjust);
    await until(() => present(apply), "adjust an earlier retry");
    const read = (selector) =>
      js("return document.querySelector(arguments[0]).valueAsNumber", selector);
    assert.equal(await read(clip), 6);
    assert.equal(await read(bpm), 125);
    await value('[aria-label="导入音轨"]', 2);
    await send("/window/rect", { width: 780, height: 560, x: 0, y: 0 });
    assert.ok(
      await js(`
       const bpm=document.querySelector(".import-fields input[max='300']");
       return bpm.getBoundingClientRect().bottom<=document.querySelector(".modal footer").getBoundingClientRect().top;
    `),
      "manual BPM hidden at minimum size",
    );
    await screenshot("match-retry");
    await click(".input-listen button");
    await until(
      () =>
        js(
          'const a=document.querySelector(".input-listen audio"); return a && !a.paused&&a.currentTime>0.09&&Math.abs(a.duration-6)<0.08',
        ),
      "preview one failed batch row",
    );
    await click(apply);
    await rows("done,done");
    assert.equal(
      await js("return document.querySelectorAll('.batch-gain').length"),
      2,
    );
    assert.equal(
      await js("return document.querySelectorAll('.batch-gain')[1].innerText"),
      prior,
    );
    assert.deepEqual(readFileSync(completed), bytes);
    assert.equal(statSync(completed).mtimeMs, stamp);
    const second = JSON.parse(
      execFileSync(cli, [
        "check",
        join(path, "Two audio tracks.mdm"),
        "--deep",
        "--json",
      ]),
    );
    assert.equal(second.title, "Orbit Two");
    assert.equal(second.bpm, 125);
    assert.ok(Math.abs(second.duration_seconds - 6) < 0.06);
    await screenshot("match-results");
    await click('[data-verify="0"]');
    await until(
      () => present('.archive-lead[data-state="verified"]'),
      "deep check one result",
    );
    assert.match(await text(".archive-title"), /Orbit Two/);
    await click('[aria-label="关闭"]');
    assert.equal(await text("h1"), "Orbit");
    assert.ok(!(await present(".commandbar .dot")));
    console.log(
      "Batch loudness, failed track adjustment, retry retention and unchanged completed file OK",
    );
  },
);
