import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    send,
    js,
    click,
    present,
    until,
    text,
    screenshot,
    key,
    folder,
    cli,
    chooseFile,
  }) => {
    const row = '.report[data-level="3"]';
    const open = async () => {
      await click(".commandbar .primary");
      await until(() => present(row), "preflight three levels");
    };
    const jump = async (action, level = 3) => {
      const selector =
        '.report[data-level="' + level + '"] [data-action="' + action + '"]';
      const target = await js(
        "return document.querySelector(arguments[0]).dataset.time",
        selector,
      );
      await click(selector);
      await until(
        async () =>
          !(await present(".modal")) &&
          (await text(".clock")).startsWith(target),
        "jump to " + action,
      );
      assert.match(
        await text(".editor-head [aria-pressed=true]"),
        [/简单/, /困难/, /大师/][level - 1],
      );
    };
    await open();
    assert.equal(
      await js("return document.querySelectorAll('.report').length"),
      3,
    );
    assert.ok(
      await js(
        "return [...document.querySelectorAll('.report')].every(row=>row.querySelectorAll('rect').length>=16)",
      ),
    );
    await screenshot("review");
    async function exercise(level, caption) {
      const action =
        '.report[data-level="' + level + '"] [data-action="practice-peak"]';
      const range = await js(
        "return document.querySelector(arguments[0]).title.slice(3)",
        action,
      );
      await click(action);
      const approve = '[data-action="practice-check"]';
      await until(
        () => present(approve),
        "practice without editing A/B markers",
      );
      assert.match(await text(".trial-intro"), caption);
      assert.ok((await text(".trial-intro")).includes(range));
      await click(approve);
      await until(
        () => present('[data-action="practice-export"]:enabled'),
        "review automatic passage",
      );
      assert.match(await text(".modal footer"), /返回预检/);
      await click(".modal footer button");
      await until(() => present(row), "back to previous report");
    }
    await exercise(1, /简单/);
    assert.ok(!(await present(".commandbar .dot")));
    assert.match(await text(".editor-head [aria-pressed=true]"), /大师/);
    await click(row + " .expand");
    await until(
      () => present(row + " .chart-details:not([hidden])"),
      "chart details",
    );
    const more = await text(row + " .chart-details");
    assert.match(more, /跨轨点按/);
    assert.match(more, /最长快段/);
    await js("document.querySelector('.review-charts').scrollTop=10000");
    await screenshot("workload");
    await jump("dense");
    assert.ok(
      !(await present(".commandbar .dot")),
      "navigation dirtied the project",
    );
    await open();
    await jump("lane", 1);
    await click(".tabbar button:nth-child(2)");
    await js(`
     const input=document.querySelector('[role=tabpanel]:not([hidden]) input[type=number]');
     Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,"2.5");
     input.dispatchEvent(new Event("input",{bubbles:true}));
  `);
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    await open();
    assert.match(await text(".review-intro"), /00:29\.500/);
    assert.ok(await present(".trim-count"));
    assert.ok(
      await js(`
    const modal=document.querySelector(".modal");
    return modal.scrollWidth<=modal.clientWidth && modal.scrollHeight<=modal.clientHeight+1 &&
      modal.querySelector("footer").getBoundingClientRect().bottom<=innerHeight;
  `),
      "footer must remain visible even when the reports scroll",
    );
    assert.ok(
      await js(`
      const more=document.querySelector('.report[data-level="3"] .expand');
      return more.getBoundingClientRect().bottom<=document.querySelector(".modal footer").getBoundingClientRect().top+1;
    `),
      "all three difficulty rows should be reachable at minimum height",
    );
    await screenshot("review-compact");
    const from = await js(
      "return document.querySelector(arguments[0]).title.slice(3,12)",
      row + " [data-action=practice-peak]",
    );
    assert.ok(from >= "00:02.500");
    await exercise(3, /大师/);
    assert.match(await text(".review-intro"), /00:29\.500/);
    await js("document.querySelector('.density').focus()");
    await key("\uE011"); // Home = cropped time zero
    await key("\uE014"); // ArrowRight = one bin
    await key("\uE007"); // Enter
    await until(
      async () => (await text(".clock")).startsWith("00:04.500"),
      "cropped density to original timestamp",
    );
    assert.equal(await present(".modal"), false);
    await open();
    await jump("peak", 2);
    await open();
    await jump("rest", 3);
    console.log(
      "Density, lane pressure, run, gap, compact footer and cropped seek OK",
    );
    await click(".tabbar button:nth-child(3)");
    const individual = ".density-mode button:nth-child(2)";
    const uniform = ".density-mode button:first-child";
    const settings = () =>
      js(
        'return Array.from(document.querySelectorAll(".density-slider input"),el=>el.valueAsNumber)',
      );
    await click(individual);
    await click('[data-preset="进阶"]');
    assert.deepEqual(await settings(), [120, 140, 180]);
    await js(
      "document.querySelector('.density-controls').scrollIntoView({block:'center'})",
    );
    await screenshot("density-controls");
    await click(uniform);
    assert.deepEqual(await settings(), [100]);
    await click(individual);
    assert.deepEqual(await settings(), [120, 140, 180]);
    await click("[role=tabpanel] .primary");
    await until(
      async () => !(await present(".tabbar .dot")) && !(await present(".busy")),
      "commit three densities",
    );
    await click('[aria-label="撤销"]');
    await until(
      async () => (await settings()).length === 1,
      "undo per-level settings",
    );
    await click('[aria-label="重做"]');
    await until(
      async () => (await settings()).length === 3,
      "redo per-level settings",
    );
    const saved = join(folder, "levels.mdc");
    await chooseFile('.commandbar [aria-label="保存工程"]', saved);
    await until(() => existsSync(saved), "save customized draft");
    const check = JSON.parse(execFileSync(cli, ["check", saved, "--json"]));
    assert.equal(check.unapplied, false);
    assert.deepEqual(check.level_density, [120, 140, 180]);
    console.log("Density presets, undo and CLI project reload OK");
  },
);
