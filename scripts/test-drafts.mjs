// Round-trip a pending project in a private Linux WebKitGTK window.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    folder,
    cli,
    chooseFile,
    click,
    present,
    until,
    count,
    js,
    text,
    screenshot,
  }) => {
    const editTab = ".tabbar button:nth-child(3)";
    const save = '.commandbar button[aria-label="保存工程"]';
    const restore = 'button[data-action="restore"]';
    const first = ".checks input";
    const current = () =>
      js("return document.querySelector(arguments[0]).checked", first);
    const sameCount = await count();
    const draft = join(folder, "pending.mdc");
    const old = join(folder, "legacy.mdc");
    await click(editTab);
    await until(() => present(first), "arrangement");
    assert.ok(await current());
    await click(first);
    await until(() => present(restore), "pending controls");
    assert.match(await text(".state"), /未保存/);
    await click(first);
    await until(async () => !(await present(restore)), "equivalent controls");
    await click(first);
    await chooseFile(save, draft);
    await until(
      async () =>
        existsSync(draft) && (await text(".state")).includes("草稿已保存"),
      "persist draft",
    );
    const info = JSON.parse(execFileSync(cli, ["check", draft, "--json"]));
    assert.ok(info.can_restore && info.unapplied);
    execFileSync("python3", [
      "-c",
      `
import json, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as source, zipfile.ZipFile(sys.argv[2],"x") as dest:
    for item in source.namelist():
        data = source.read(item)
        if item == "project.json":
            record = json.loads(data)
            assert record.pop("applied_generation")["features"][0] == "holds"
            assert "holds" not in record["settings"]["features"]
            data = json.dumps(record).encode()
        dest.writestr(item, data)
`,
      draft,
      old,
    ]);
    async function reopen(file) {
      // Saving now updates the caption immediately. Wait for a new inspector,
      // not just the same basename, when opening the project we just wrote.
      await js("window.previousInspector=document.querySelector('.inspector')");
      await chooseFile("button.open", join(folder, file));
      await until(
        async () =>
          (await text(".filename")) === file &&
          (await js(
            "return !window.previousInspector.isConnected && !document.querySelector('.shell[inert]')",
          )),
        "open " + file,
      );
      await js("delete window.previousInspector");
      await click(editTab);
      await until(() => present(restore), "reopened pending controls");
      assert.equal(await current(), false);
      assert.equal(await count(), sameCount);
    }
    await reopen("pending.mdc");
    assert.match(await text(restore), /还原制谱参数/);
    await screenshot("pending");
    await click(restore);
    assert.ok(await current());
    assert.equal(await count(), sameCount);
    await click(".commandbar .primary");
    await until(
      () => present(".report"),
      "inspect canonical chart after restore",
    );
    await click('button[aria-label="关闭"]');
    const checked = join(folder, "checked.mdc");
    await chooseFile(save, checked);
    await until(
      async () => existsSync(checked) && !(await present(".commandbar .dot")),
      "save restored",
    );
    await reopen("legacy.mdc");
    assert.match(await text(restore), /沿用旧谱/);
    await click(restore);
    await until(
      async () => !(await present(restore)),
      "explicitly accept stored recipe",
    );
    assert.equal(await current(), false);
    assert.equal(await count(), sameCount);
    await click('[aria-label="撤销"]');
    await until(() => present(restore), "undo reopens legacy choice");
    assert.match(await text(restore), /沿用旧谱/);
    console.log("Pending controls, saved baseline, legacy choice and undo OK");
  },
);
