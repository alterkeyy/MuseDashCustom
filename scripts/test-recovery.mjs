// One real inactivity timer. Only writes fixtures in the private test home.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    folder,
    cli,
    js,
    send,
    click,
    present,
    text,
    until,
    chooseFile,
    screenshot,
  }) => {
    const path = join(folder, "private.mdc");
    const second = join(folder, "replacement.mdc");
    const tool = '[data-tool="recover"]';
    const state = (status) => present('.recover[data-state="' + status + '"]');
    const savedTitle = (file) =>
      JSON.parse(execFileSync(cli, ["check", file, "--json"])).title;
    const edit = async (name) => {
      await js(
        `
    const input=document.querySelector('[role=tabpanel]:not([hidden]) input');
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(input,arguments[0]);
    input.dispatchEvent(new Event("input",{bubbles:true}));
   `,
        name,
      );
      await until(async () => (await text("h1")) === name, "edit title");
    };
    const dirty = () => present(".commandbar .dot");
    await click(".commandbar .text");
    await chooseFile(tool, path);
    await until(() => state("current"), "first copy");
    assert.equal(savedTitle(path), "Orbit");
    assert.ok(!(await dirty()));
    const first = statSync(path).mtimeMs;
    const started = Date.now();
    await edit("Snapshot after idle");
    await until(() => state("pending"), "pending snapshot");
    // Reopen and close a modal. Its lifetime must not reset the edit clock.
    await click(".commandbar .text");
    await until(() => present(tool), "tools");
    await click('.modal button[aria-label="关闭"]');
    await until(async () => !(await present(".modal")), "unlocked");
    while (Date.now() - started < 85000 && statSync(path).mtimeMs === first)
      await wait(1000);
    const elapsed = Date.now() - started;
    assert.ok(elapsed >= 58000 && elapsed < 85000, "autosave time " + elapsed);
    await until(() => state("current"), "timer finished");
    assert.ok(await dirty(), "recovery must not clear manual-save state");
    assert.equal(savedTitle(path), "Snapshot after idle");
    console.log("Real idle recovery after", elapsed, "ms OK");
    await edit("Immediate recovery");
    await until(() => state("pending"), "second edit");
    await click(".recover");
    await until(() => state("current"), "save on request");
    assert.equal(savedTitle(path), "Immediate recovery");
    assert.ok(await dirty());

    await edit("Latest unsaved");
    await until(() => state("pending"), "pending before external edit");
    writeFileSync(path, "externally changed");
    await click(".recover");
    await until(() => state("paused"), "pause on external change");
    assert.equal(readFileSync(path, "utf8"), "externally changed");
    assert.equal(await text("h1"), "Latest unsaved");
    await send("/window/rect", { width: 780, height: 570, x: 0, y: 0 });
    assert.ok(
      await js(
        "const bar=document.querySelector('.status');return bar.scrollWidth<=bar.clientWidth+1;",
      ),
    );
    assert.ok(
      await js(`
       const button=document.querySelector(".recover");
       const box=button.getBoundingClientRect();
       return box.width>0&&box.height>0&&button.contains(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2));
    `),
      "compact recovery action hidden or covered by an error",
    );
    await screenshot("paused-recovery");
    await chooseFile(".recover", null);
    await until(
      () => present('.recover[data-state="paused"]:enabled'),
      "cancel keeps the safe state",
    );
    await chooseFile(".recover", second);
    await until(() => state("current"), "choose new destination");
    assert.equal(savedTitle(second), "Latest unsaved");
    assert.equal(readFileSync(path, "utf8"), "externally changed");
    await click(".commandbar .text");
    await until(() => present(tool), "disable command");
    await click(tool);
    await until(
      async () => !(await present(".recover")),
      "turn off automatic updates",
    );
    assert.equal(savedTitle(second), "Latest unsaved");
    assert.ok(await dirty());
    console.log(
      "Manual update, external revision, compact status, alternate destination, retained copy OK",
    );
  },
);
