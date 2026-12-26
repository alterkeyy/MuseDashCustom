// Compare exactly the same edit in an interactive session and the CLI.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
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
    const open = '[data-action="align-region"]';
    const preview = '[data-action="align-preview"]';
    const accept = '[data-action="align-accept"]';
    const save = '.commandbar [aria-label="保存工程"]';
    const dirty = ".commandbar .dot";
    const initial = await count();
    const store = async (name) => {
      const path = join(folder, name + ".mdc");
      await chooseFile(save, path);
      await until(
        async () => existsSync(path) && !(await present(dirty)),
        "save " + name,
      );
      return path;
    };
    await click(".tabbar button:nth-child(4)");
    assert.ok(await present(open + ":disabled"));
    await mark(1, 1);
    await mark(2, 7);
    const before = await store("original");
    await click(open);
    await until(() => present(preview), "open timing tool");
    await value('[aria-label="校准网格"]', 0);
    await click(preview);
    await until(() => present(".kept-notes"), "zero shift result");
    assert.ok(await present(accept + ":disabled"));
    assert.match(await text(".kept-notes"), /没有需要移动/);
    const offset = '.align-grid input[min="-250"]';
    await value(offset, 30);
    await until(
      async () => !(await present(".kept-notes")),
      "invalidate previous timing plan",
    );
    await click(preview);
    await until(() => present(accept + ":enabled"), "new timing candidate");
    assert.match(await text(".delta"), /30\.0 ms/);
    assert.ok(!(await present(dirty)));
    const counts = await js(
      'return Array.from(document.querySelectorAll(".excerpt div span:first-of-type"),el=>el.innerText)',
    );
    assert.equal(counts[0], counts[1]);
    await screenshot("align-review");
    await click('[data-side="after"]');
    await until(
      () =>
        js(
          'const el=document.querySelector(".trial-audio audio");return el&&!el.paused&&el.currentTime>0.09',
        ),
      "listen to moved gestures",
    );
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    assert.ok(
      await js(`
  const m=document.querySelector(".align-body"),f=document.querySelector(".modal footer");
  return m.clientWidth+1>=m.scrollWidth&&f.getBoundingClientRect().bottom<=innerHeight;
 `),
    );
    assert.ok(
      await js(`
      const button=document.querySelector('[data-action="align-preview"]');
      const r=button.getBoundingClientRect();
      return button.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
    `),
      "an earlier success notice obstructed the new dialog",
    );
    await screenshot("align-compact");
    await click(accept);
    await until(
      () => present('[aria-label="撤销"]:enabled'),
      "accepted one edit",
    );
    assert.equal(await count(), initial);
    await click('[aria-label="撤销"]');
    await until(() => present('[aria-label="重做"]:enabled'), "undo timing");
    await click('[aria-label="重做"]');
    await until(() => present('[aria-label="重做"]:disabled'), "redo timing");
    assert.equal(await count(), initial);
    const after = await store("from-window");
    const reference = join(folder, "from-cli.mdc");
    const result = JSON.parse(
      execFileSync(cli, [
        "align",
        before,
        "--level",
        "3",
        "--range",
        "1",
        "7",
        "--snap",
        "0",
        "--shift-ms",
        "30",
        "--json",
        "-o",
        reference,
      ]),
    );
    const read = (file) =>
      JSON.parse(
        execFileSync("python3", [
          "-c",
          "import zipfile,sys;print(zipfile.ZipFile(sys.argv[1]).read('project.json').decode())",
          file,
        ]),
      );
    assert.ok(result.alignment.moved > 0);
    const actual = read(after);
    assert.deepEqual(actual, read(reference));
    assert.notDeepEqual(actual.charts["3"], read(before).charts["3"]);
    console.log(
      "No-op, invalidation, equal totals, audition, compact review, history and CLI alignment parity OK",
    );
  },
);
