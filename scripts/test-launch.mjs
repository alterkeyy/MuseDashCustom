// The webview receives only native process arguments, not paths from a page URL.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { join, relative } from "node:path";
import { writeFileSync } from "node:fs";
import { withStudio } from "./webkit-driver.mjs";

const filename = "中文 + #1.mdc";
await withStudio(
  async ({ text, present, count }) => {
    assert.equal(await text(".filename"), filename);
    assert.ok((await count()) > 0);
    assert.ok(!(await present(".commandbar .dot")));
    console.log("Relative Unicode project argument opens without a draft OK");
  },
  {
    launch(folder, cli) {
      const file = join(folder, filename);
      execFileSync(cli, ["demo", "-o", file]);
      return ["--", relative(process.cwd(), file)];
    },
  },
);

await withStudio(
  async ({ click, present, until, text }) => {
    assert.equal(await text(".filename"), "未打开曲目");
    assert.equal(await text(".empty h1"), "从本地歌曲开始");
    await click(".empty .actions button:nth-child(2)");
    await until(() => present(".editor"), "open example from blank");
    assert.equal(await text(".filename"), "Orbit · 示例工程");
    console.log("Optional blank launch and example action OK");
  },
  { launch: () => ["--blank"], ready: ".empty" },
);

for (const [extension, kind] of [
  ["mdc", "batchSetup"],
  ["mdm", "pack"],
]) {
  await withStudio(
    async ({ click, until, present, text }) => {
      assert.ok(!(await present(".editor")));
      assert.match(await text(".modal"), /First\./);
      assert.match(await text(".modal"), /Second\./);
      await click('.modal [aria-label="关闭"]');
      await until(
        async () => !(await present(".modal")),
        "cancel launch selection",
      );
      assert.equal(await text(".filename"), "未打开曲目");
      console.log(
        "Launch list awaits confirmation without decoding: " + kind + " OK",
      );
    },
    {
      launch(folder) {
        const files = ["First", "Second"].map((name) =>
          join(folder, name + "." + extension),
        );
        // Placeholder bytes would fail if launch silently started a conversion.
        for (const file of files)
          writeFileSync(file, "pending", { flag: "wx" });
        return [files[0], files[1], files[0]];
      },
      ready: '.modal[data-panel="' + kind + '"] footer',
    },
  );
}

await withStudio(
  async ({ folder, text, present }) => {
    const problem = await text(".empty [role=alert]");
    assert.match(problem, /第 1 项/);
    assert.ok(!problem.includes(folder));
    assert.ok(await present(".empty .primary"));
    console.log(
      "Missing launch input identifies the item without exposing a directory OK",
    );
  },
  {
    launch: (folder) => [join(folder, "missing.wav")],
    ready: ".empty [role=alert]",
  },
);
