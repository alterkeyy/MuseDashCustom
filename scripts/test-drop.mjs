import assert from "node:assert/strict";
import { copyFileSync } from "node:fs";
import { join } from "node:path";
import { spawn, execFileSync } from "node:child_process";
import { setTimeout as wait } from "node:timers/promises";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    folder,
    cli,
    send,
    until,
    text,
    present,
    click,
    screenshot,
    press,
  }) => {
    const file = (name) => join(folder, name);
    const one = file("测试 #1 +.mdc"),
      two = file("second.mdc"),
      first = file("one.mdm"),
      second = file("two.mdm");
    execFileSync(cli, ["demo", "-o", one]);
    execFileSync(cli, ["generate", one, "-o", first]);
    copyFileSync(one, two);
    copyFileSync(first, second);
    await send("/window/rect", { x: 0, y: 0, width: 1050, height: 740 });
    const tool = (...args) =>
      execFileSync("xdotool", args, {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "ignore"],
      }).trim();
    async function drag(files, beforeDrop) {
      const source = spawn(
        "/usr/bin/python3",
        ["scripts/drag_source.py", ...files],
        {
          stdio: "inherit",
          env: {
            ...process.env,
            HOME: folder,
            GDK_BACKEND: "x11",
            GSETTINGS_BACKEND: "memory",
          },
        },
      );
      try {
        let id;
        await until(() => {
          if (source.exitCode !== null) throw Error("GTK source exited early");
          try {
            id = tool(
              "search",
              "--onlyvisible",
              "--name",
              "^Studio test file drag$",
            )
              .split("\n")
              .pop();
            return !!id;
          } catch {
            return false;
          }
        }, "drag source ready");
        tool("mousemove", "--window", id, "90", "50");
        tool("mousedown", "1");
        try {
          tool("mousemove", "--window", id, "20", "50");
          await wait(150);
          for (const [x, y] of [
            [1080, 200],
            [840, 300],
            [570, 350],
            [340, 350],
          ]) {
            tool("mousemove", String(x), String(y));
            await wait(90);
          }
          await until(() => present(".drop"), "drag into Studio");
          if (beforeDrop) await beforeDrop();
        } finally {
          tool("mouseup", "1");
        }
        // Let GTK finish transferring the URI list before closing the source.
        await wait(325);
      } finally {
        source.kill();
        if (source.exitCode === null && source.signalCode === null)
          await new Promise((resolve) => source.once("exit", resolve));
      }
    }
    await drag([one], async () => {
      assert.match(await text(".drop"), /测试 #1 \+\.mdc/);
      await screenshot("drop");
    });
    await until(
      async () =>
        (await text(".filename")) === "测试 #1 +.mdc" &&
        !(await present(".busy")),
      "unicode file",
    );
    console.log("GTK drop with spaces and URI punctuation OK");
    await drag([one, two], async () =>
      assert.ok(await present(".drop[data-drop=batchSetup]")),
    );
    await until(() => present(".batch-list"), "multiple projects in queue");
    assert.match(await text(".batch-list"), /second.mdc/);
    await click('[aria-label="关闭"]');
    await drag([first, second], async () =>
      assert.ok(await present(".drop[data-drop=pack]")),
    );
    await until(() => present(".modal[data-panel=pack]"), "albums to pack");
    assert.match(await text(".list"), /two.mdm/);
    await click('[aria-label="关闭"]');
    console.log("Multi-file batch and album routing OK");
    await drag([two], async () => {
      await press("KeyK", true);
      await until(() => present(".palette"), "open tool while drag is active");
    });
    await until(
      async () => !(await present(".drop")),
      "dismiss stale drag overlay",
    );
    await click('[aria-label="关闭"]');
    await until(async () => !(await present(".modal")), "dismiss tools");
    assert.ok(!(await present(".drop")));
    assert.equal(await text(".filename"), "测试 #1 +.mdc");
    console.log("Receiving a drop while locked kept the original project OK");
  },
);
