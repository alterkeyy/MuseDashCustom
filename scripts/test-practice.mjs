// Practice exports must not accept or rewrite pending edits in the active song.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    cli,
    folder,
    send,
    js,
    until,
    text,
    present,
    click,
    screenshot,
    count,
    chooseFile,
    mark,
    value,
  }) => {
    const launch = '[data-action="practice-region"]';
    const review = '[data-action="practice-check"]';
    const save = '[data-action="practice-export"]';
    const dirty = ".commandbar .dot";
    const initial = await count();
    const title = await text("h1");
    const source = join(folder, "studio.mdc");
    await click(".tabbar button:nth-child(4)");
    assert.ok(await present(launch + ":disabled"));
    await mark(1, 0.1);
    await mark(2, 0.4);
    await click(launch);
    await until(() => present(review), "empty range review");
    await click(review);
    await until(
      () => present('.practice-body [role="alert"]'),
      "inline explanation",
    );
    assert.match(await text('.practice-body [role="alert"]'), /没有完整音符/);
    assert.ok(await present(save + ":disabled"));
    await click(".modal footer button");
    await mark(2, 9);
    await mark(1, 5);
    await chooseFile('.commandbar [aria-label="保存工程"]', source);
    await until(
      async () => existsSync(source) && !(await present(dirty)),
      "saved baseline",
    );
    const bytes = readFileSync(source);
    await click('[data-action="protect"]');
    await until(
      () => present('[data-action="protect"]:disabled'),
      "protect practice range",
    );
    assert.ok(await present(dirty));
    await click(launch);
    await until(() => present(review), "practice review");
    assert.ok(await present(save + ":disabled"));
    const number = '.practice-body input[max="12"]';
    await value(number, 0);
    assert.ok(await present(review + ":disabled"));
    assert.match(await text(".practice-note"), /轮数/);
    await value(number, 3);
    await click('[data-rate="75"]');
    await click(review);
    await until(() => present(save + ":enabled"), "initial plan");
    assert.match(await text(".practice-note"), /1 组长按或连打/);
    await value('.practice-body input[max="5000"]', 750);
    assert.ok(await present(save + ":disabled"));
    assert.ok(!(await present(".practice-plan")));
    await click(review);
    await until(() => present(save + ":enabled"), "revised plan");
    assert.match(await text(".pass-labels"), /00:20\.250/);
    const numbers = await js(
      'return Array.from(document.querySelectorAll(".practice-counts dd"),el=>parseInt(el.innerText))',
    );
    assert.ok(numbers[0] > 0);
    assert.equal(numbers[1], numbers[0] * 3);
    assert.equal(numbers[2], 90);
    await screenshot("practice");
    await click('[data-side="after"]');
    await until(
      () =>
        js(
          'const a=document.querySelector(".trial-audio audio");return a&&!a.paused&&a.currentTime>0.1',
        ),
      "practice audition",
    );
    await click('[data-side="after"]');
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    assert.ok(
      await js(`
    const m=document.querySelector(".practice-body"),f=document.querySelector(".modal footer");
    const audition=m.querySelector(".trial-audio button").getBoundingClientRect();
    return m.clientWidth+1>=m.scrollWidth&&f.getBoundingClientRect().bottom<=innerHeight&&audition.bottom<=f.getBoundingClientRect().top;
  `),
    );
    await screenshot("practice-compact");
    await chooseFile(save, null);
    await until(
      () => present(save + ":enabled"),
      "review persists after cancelling picker",
    );
    const path = join(folder, "practice.mdm");
    await chooseFile(save, path);
    await until(
      async () => existsSync(path) && !(await present(".modal")),
      "practice export",
    );
    const report = JSON.parse(
      execFileSync(cli, ["check", path, "--deep", "--json"]),
    );
    assert.match(report.title, /大师练习.*75% ×3/);
    assert.deepEqual(Object.keys(report.charts), ["3"]);
    assert.equal(report.charts["3"].objects, numbers[1]);
    assert.equal(report.bpm, 90);
    assert.ok(Math.abs(report.duration_seconds - 20.25) < 0.03);
    assert.equal(await text("h1"), title);
    assert.equal(await count(), initial);
    assert.ok(await present(dirty));
    assert.deepEqual(readFileSync(source), bytes);
    await click('[aria-label="撤销"]');
    await until(
      () => present('[data-action="protect"]:enabled'),
      "undo previous protection",
    );
    await chooseFile("button.open", path);
    await until(
      () => present('.modal[data-panel="discard"]'),
      "previous draft is still protected",
    );
    await click(".modal footer button:nth-child(2)");
    await until(() => present(".album-origin"), "identified single difficulty");
    assert.match(await text(".album-origin"), /原包收录大师档/);
    assert.match(await text(".eyebrow"), /原包已有/);
    const supplement = '.editor-head button[data-supplement="true"]';
    assert.equal(
      await js(
        "return document.querySelectorAll(arguments[0]).length",
        supplement,
      ),
      2,
    );
    await click(supplement);
    assert.match(await text(".eyebrow"), /自动补编/);
    assert.equal(
      await js(
        'return document.querySelectorAll(".difficulty input:checked").length',
      ),
      1,
    );
    await click(".difficulty input");
    assert.match(await text(".eyebrow"), /自动补编/);
    await screenshot("supplement");
    const editable = join(folder, "editable.mdc");
    await chooseFile('.commandbar [aria-label="保存工程"]', editable);
    await until(
      async () => existsSync(editable) && !(await present(dirty)),
      "save supplemented levels",
    );
    await chooseFile("button.open", editable);
    await until(
      async () => !(await present(".album-origin,.busy")),
      "reopen editable copy",
    );
    assert.ok(!(await present(supplement)));
    assert.equal(
      await js(
        'return document.querySelectorAll(".difficulty input:checked").length',
      ),
      2,
    );
    console.log(
      "Single-level source, supplemented tabs, independent export selection and editable copy OK",
    );
    console.log(
      "Practice with protected holds, preview, compact viewport, picker cancellation, separate album and intact undo OK",
    );
  },
);
