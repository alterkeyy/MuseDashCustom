// Confirm that a broken local tool does not trap the user on the launch screen.
import assert from "node:assert/strict";
import { copyFileSync, renameSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

const tools = ["ffmpeg", "ffprobe"];
await withStudio(
  async ({ click, present, text, until, folder, screenshot }) => {
    assert.ok(!(await text(".empty [role=alert]")).includes(folder));
    assert.ok(!(await present("[data-sonner-toast]")));
    await screenshot("startup-error");
    await click('.empty [data-tool="doctor"]');
    await until(() => present(".diagnosis"), "environment report");
    assert.match(await text(".diagnosis-summary"), /需要修复/);
    const detail = await text(".diagnosis");
    assert.ok(
      !detail.includes(folder),
      "diagnostic exposed its working directory",
    );
    assert.ok(!detail.includes("/home/"), "diagnostic exposed a user path");
    assert.match(detail, /无法启动/);
    await screenshot("failed-check");
    // Only our own non-executable fixtures are moved. The real FFmpeg is now
    // found through PATH without changing the system installation.
    for (const name of tools)
      renameSync(join(folder, name), join(folder, name + ".disabled"));
    await click(".modal footer button:first-child");
    await until(
      async () => (await text(".diagnosis-summary")).includes("基础转码可用"),
      "recheck after repair",
    );
    await screenshot("repaired-check");
    await click('button[aria-label="关闭"]');
    await click(".empty .actions button:nth-child(2)");
    await until(
      async () => (await present(".editor")) && !(await present(".busy")),
      "recover editor",
    );
    assert.equal(await text("h1"), "Orbit");
    assert.ok(
      !(await present(".commandbar .dot")),
      "checks must not modify the project",
    );
    console.log("Missing media tools, private report and retry OK");
  },
  {
    ready: ".empty [role=alert]",
    prepare(original, folder) {
      const copy = join(folder, "studio");
      copyFileSync(original, copy);
      for (const name of tools)
        writeFileSync(join(folder, name), "unavailable", {
          flag: "wx",
          mode: 0o600,
        });
      return copy;
    },
  },
);
