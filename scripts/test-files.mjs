// A native file chooser may be asynchronous. Editing, cancellation and focus
// changes must not turn a stale save into permission to discard another draft.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({ folder, cli, js, text, click, present, until, chooseFile }) => {
    const save = ".commandbar button[aria-label=保存工程]";
    const dirty = ".commandbar .dot";
    async function changeTitle(title) {
      await js(
        `
      const input=document.querySelector('[role=tabpanel]:not([hidden]) input');
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(input,arguments[0]);
      input.dispatchEvent(new Event("input",{bubbles:true}));
    `,
        title,
      );
      await until(async () => (await text("h1")) === title, "new title");
    }
    await changeTitle("Draft A");
    const file = join(folder, "created.mdc");
    await chooseFile(save, null);
    await until(
      async () => !(await present(".shell[inert]")),
      "cancel system picker",
    );
    assert.ok(await present(dirty), "cancel cannot mark the project saved");
    let watched = false;
    await chooseFile(save, file, async () => {
      watched = true;
      assert.ok(await present(".shell[inert]"), "picker must own the session");
      // Simulate a delayed input update in the WebView while a native dialog is
      // open. The user cannot dispatch these events through an inert control.
      await changeTitle("Draft B");
    });
    assert.ok(watched, "save did not invoke the picker check");
    await until(
      () => js('return document.body.innerText.includes("工程已变化")'),
      "stale save prevented",
    );
    assert.ok(!existsSync(file));
    assert.ok(await present(dirty));
    await chooseFile(save, file);
    await until(
      async () => existsSync(file) && !(await present(dirty)),
      "save fresh draft",
    );
    assert.equal(await text(".filename"), "created.mdc");
    assert.equal(
      JSON.parse(execFileSync(cli, ["check", file, "--json"])).title,
      "Draft B",
    );
    await changeTitle("Draft C");
    await click(".commandbar .primary");
    await until(() => present(".report"), "export preflight");
    await chooseFile(".modal footer .primary", null);
    await until(
      () => present(".modal:not([inert]) .report"),
      "cancel keeps report",
    );
    assert.ok(
      await present(dirty),
      "cancel export cannot mark the project saved",
    );
    await click("button[aria-label=关闭]");
    await chooseFile("button.open", file);
    await until(
      () => present(".modal[data-panel=discard]"),
      "unsaved edits protected",
    );
    await click(".modal footer button:first-child");
    assert.equal(await text("h1"), "Draft C");
    console.log(
      "Cancelled pickers, stale save protection and active project caption OK",
    );
  },
);
