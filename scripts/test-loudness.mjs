// Optional measurement never edits the song until the user applies a gain.
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    folder,
    js,
    click,
    until,
    present,
    text,
    chooseFile,
    screenshot,
    send,
    count,
  }) => {
    const dirty = ".commandbar .dot";
    const open = '[data-action="loudness"]';
    const apply = '[data-action="apply-gain"]';
    const peak = '[data-action="go-peak"]';
    const input = '[role="tabpanel"]:not([hidden]) input[min="-24"]';
    const value = () =>
      js("return document.querySelector(arguments[0]).valueAsNumber", input);
    const inspect = async () => {
      await click(open);
      await until(
        () => present(".levels-report"),
        "measured trim and gain choices",
      );
    };
    const initial = await count();
    await click(".tabbar button:nth-child(2)");
    assert.equal(await value(), 0);
    await inspect();
    assert.ok(!(await present(dirty)));
    assert.ok(await present('[data-goal="-16"][aria-pressed=true]'));
    assert.ok(await present('.peak-plot svg[role="img"]'));
    assert.match(await text(".levels-report"), /LUFS/);
    assert.match(await text(".levels-report"), /dBTP/);
    await screenshot("gain-options");
    const top = (await text(peak)).match(/\d+:\d+\.\d{3}/)?.[0];
    assert.ok(top);
    await click(peak);
    await until(
      async () => (await text(".clock")).startsWith(top),
      "seek to the original song time",
    );
    assert.equal(await count(), initial);
    assert.ok(!(await present(dirty)));
    await inspect();
    await click('[data-goal="-20"]');
    await until(
      () => present('[data-goal="-20"][aria-pressed=true]'),
      "new target",
    );
    const amount = parseFloat(
      await text(".levels-report tbody tr:last-child td:first-of-type"),
    );
    assert.ok(Number.isFinite(amount) && amount !== 0);
    const listen = async (side) => {
      await click('[data-side="' + side + '"]');
      await until(
        () =>
          js(
            `
     const player=document.querySelector(".trial-audio audio");
     return !!document.querySelector('[data-side="'+arguments[0]+'"][aria-pressed=true]')&&
       !player.paused&&player.currentTime>0.08&&Math.abs(player.duration-8)<.08;
   `,
            side,
          ),
        "audition " + side,
      );
      return js('return document.querySelector(".trial-audio audio").src');
    };
    const base = await listen("before");
    const next = await listen("after");
    assert.notEqual(base, next);
    assert.equal(await listen("before"), base);
    await js('window.previewMix=document.querySelector(".trial-audio audio");');
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 570 });
    assert.ok(
      await js(`
   const el=document.querySelector(".mix-body");
   const footer=document.querySelector(".modal footer");
   return el.scrollWidth<=el.clientWidth+1&&footer.getBoundingClientRect().bottom<=innerHeight;
 `),
    );
    await screenshot("gain-compact");
    await click(apply);
    await until(
      async () => (await value()) === amount,
      "apply previewed fixed gain",
    );
    assert.ok(await present(dirty));
    assert.ok(!(await present(".tabbar .dot")));
    assert.equal(await count(), initial);
    assert.ok(
      await js(
        "return window.previewMix.paused&&!window.previewMix.hasAttribute('src')",
      ),
    );
    const project = join(folder, "gain.mdc");
    await chooseFile('.commandbar button[aria-label="保存工程"]', project);
    await until(
      async () => existsSync(project) && !(await present(dirty)),
      "save with gain",
    );
    const saved = JSON.parse(
      execFileSync("python3", [
        "-c",
        "import zipfile,sys;print(zipfile.ZipFile(sys.argv[1]).read('project.json').decode())",
        project,
      ]),
    );
    assert.equal(saved.settings.gain, amount);
    assert.ok(!Object.hasOwn(saved, "loudness"));
    await inspect();
    await click('[data-goal="-12"]');
    await until(
      () => present('.level-note[data-limited="true"]'),
      "peak ceiling visible",
    );
    await click('.modal button[aria-label="关闭"]');
    assert.equal(await value(), amount);
    assert.ok(!(await present(dirty)));
    console.log(
      "Peak location, matched preview excerpts, volume change, save and non-mutating cancel OK",
    );
  },
);
