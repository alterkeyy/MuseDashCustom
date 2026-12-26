// Separate key and pointer input sources exercise a real modified drag.
import assert from "node:assert/strict";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({ send, js, click, count, text, present, until, screenshot, key }) => {
    const initial = await count();
    const shift = "\uE008",
      right = "\uE014",
      home = "\uE011",
      escape = "\uE00C";
    const slider = ".scope canvas";
    await js('document.querySelector(".scope canvas").focus()');
    await key(right);
    await until(
      async () => (await text(".clock")).startsWith("00:01.000"),
      "one second",
    );
    await key(shift, right);
    await until(
      async () => (await text(".clock")).startsWith("00:06.000"),
      "five seconds",
    );
    assert.equal(
      await js(
        "return document.querySelector(arguments[0]).getAttribute('aria-valuetext')",
        slider,
      ),
      "00:06.000",
    );
    assert.ok(
      !(await present('[aria-label="删除"]')),
      "waveform key selected a note",
    );
    await key(home);
    await until(
      async () => (await text(".clock")).startsWith("00:00.000"),
      "home",
    );
    const [left, top, width, height] = await js(`
   const brush=document.querySelector('[aria-label="音符画笔"]');
   brush.value="0F";brush.dispatchEvent(new Event("change",{bubbles:true}));
   const r=document.querySelector(".timeline canvas").getBoundingClientRect();
   return [r.x+24,r.y,r.width-48,r.height];
 `);
    const x = (t) => Math.round(left + (t * width) / 8);
    const ruler = Math.round(top + 11);
    const lane = Math.round(top + 30 + (height - 30) / 4);
    const pointer = (...actions) =>
      send("/actions", {
        actions: [
          {
            type: "pointer",
            id: "mouse",
            parameters: { pointerType: "mouse" },
            actions,
          },
        ],
      });
    const modifier = (type) =>
      send("/actions", {
        actions: [
          { type: "key", id: "keyboard", actions: [{ type, value: shift }] },
        ],
      });
    const down = { type: "pointerDown", button: 0 },
      up = { type: "pointerUp", button: 0 };
    const move = (time, y) => ({
      type: "pointerMove",
      duration: 110,
      origin: "viewport",
      x: x(time),
      y,
    });
    const drag = ".drag-readout";
    await pointer(move(0.125, lane), down, move(0.375, lane));
    await until(() => present(drag), "duration while dragging a hold");
    assert.match(await text(drag), /250 ms/);
    await screenshot("hold-drag");
    await pointer(move(0.5, lane));
    await until(
      async () => (await text(drag)).includes("间隔不足"),
      "conflict warning",
    );
    await screenshot("hold-warning");
    await key(escape);
    await pointer(up);
    assert.equal(await count(), initial);
    assert.ok(
      !(await present(".commandbar .dot")) && !(await present(drag)),
      "cancel changed project",
    );
    await modifier("keyDown");
    await pointer(move(5.5, ruler), down, move(3, ruler));
    await until(
      async () => (await text(drag)).includes("A/B"),
      "reverse ruler selection",
    );
    await screenshot("interval-drag");
    await pointer(up);
    await modifier("keyUp");
    await until(
      () => present(".loop-toggle[aria-pressed=true]"),
      "range saved",
    );
    assert.equal(await count(), initial);
    assert.ok(await present(".commandbar .dot"));
    const range = ".range-hint";
    const caption = await text(range);
    assert.match(caption, /循环 00:03\.000.*00:05\.500/);
    await screenshot("interval");
    await modifier("keyDown");
    await pointer(move(3.3, ruler), down, move(3.4, ruler), up);
    await modifier("keyUp");
    await until(
      () => js('return document.body.innerText.includes("原标记已保留")'),
      "short interval rejected",
    );
    assert.equal(await text(range), caption);
    await click(".loop-toggle");
    assert.match(await text(range), /选区/);
    console.log(
      "Keyboard waveform, hold preview, Esc and reverse A/B selection OK",
    );
  },
);
