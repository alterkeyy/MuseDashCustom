// Only a local Orbit recording in a private WebKitGTK display. Input uses
// real X11 key presses in Xvfb. Timing comes from the audio element.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({ js, click, until, present, text, count, send, screenshot }) => {
    const original = await count();
    const panel = "[role=tabpanel]:not([hidden])";
    const action = (name) => '[data-action="' + name + '"]';
    const start = action("take-start");
    const review = action("take-review");
    const apply = action("take-accept");
    const pad = (lane) => '[data-lane="' + lane + '"]';
    const value = (selector, v) =>
      js(
        `
   const node=document.querySelector(arguments[0]);
   Object.getOwnPropertyDescriptor(Object.getPrototypeOf(node),"value").set.call(node,arguments[1]);
   node.dispatchEvent(new Event(node instanceof HTMLSelectElement?"change":"input",{bubbles:true}));`,
        selector,
        String(v),
      );
    const mark = async (index, second) => {
      await value(panel + " input[type=number]", second);
      await click(panel + " section:first-child .actions button");
      await until(
        async () => (await text(".clock")).startsWith("00:0" + second + ".000"),
        "marker playhead",
      );
      await click(
        panel +
          " section:nth-child(2) .actions button:nth-child(" +
          index +
          ")",
      );
    };
    const down = (value) => ({ type: "keyDown", value });
    const up = (value) => ({ type: "keyUp", value });
    const keyboard = (...actions) =>
      send("/actions", { actions: [{ id: "keyboard", type: "key", actions }] });
    const pause = () => js("return window.takePlayer.paused");
    const live = () => present('.take-console[data-phase="live"]');

    await click(".tabbar button:nth-child(4)");
    assert.ok(await present(action("record-region") + ":disabled"));
    await mark(1, 1);
    await mark(2, 7);
    await click(action("record-region"));
    await until(() => present(start + ":enabled"), "loaded recording source");
    await js('window.takePlayer=document.querySelector(".capture-body>audio")');
    assert.ok(await pause());
    assert.ok(
      !(await js(
        "return document.querySelector(arguments[0]).checked",
        action("take-replace"),
      )),
    );
    // WebKitWebDriver can lose a held key when a second key is released.
    // Exercise actual overlapping events through the private X server.
    const keyTool = (...args) =>
      execFileSync("xdotool", args, { encoding: "utf8" }).trim();
    const id = keyTool(
      "search",
      "--onlyvisible",
      "--name",
      "MuseDashCustom Studio",
    )
      .split("\n")
      .at(-1);
    assert.ok(id);
    keyTool("windowfocus", "--sync", id);
    // A focus transition after arming is correctly treated as cancellation.
    // Ubuntu runners can start without an X input focus; acquire it first.
    await until(
      () => js("return document.hasFocus()"),
      "recording window has focus",
    );
    const consoleY = () =>
      js(
        "return document.querySelector('.take-console').getBoundingClientRect().y",
      );
    const initialY = await consoleY();
    await screenshot("record-options");
    await click(start);
    await until(live, "first take");
    assert.ok(
      Math.abs(initialY - (await consoleY())) < 2,
      "record controls jumped when armed",
    );
    await keyboard(down("f"));
    await until(() => present(pad(11) + "[aria-pressed=true]"), "F is held");
    await js('window.dispatchEvent(new Event("blur"))');
    await keyboard(up("f"));
    await until(
      async () =>
        (await pause()) && (await text(".capture-body")).includes("失去焦点"),
      "lost focus stops recording",
    );
    assert.ok(!(await present(review)));
    assert.ok(await present('[aria-label="撤销"]:disabled'));
    assert.equal(await count(), original);

    await value('[aria-label="跟拍速度"]', 0.75);
    await value('[aria-label="录入吸附"]', 0);
    await click(action("take-replace"));
    await click(start);
    await until(live, "restart recording after blur");
    assert.equal(await js("return window.takePlayer.playbackRate"), 0.75);
    try {
      keyTool(
        "keydown",
        "f",
        "sleep",
        "0.22",
        "keydown",
        "j",
        "sleep",
        "0.095",
        "keyup",
        "j",
      );
      await until(
        () => present(pad(11) + "[aria-pressed=true]"),
        "held F survives J tap",
      );
      await screenshot("recording");
      keyTool(
        "sleep",
        "0.16",
        "keyup",
        "f",
        "sleep",
        "0.32",
        "keydown",
        "--delay",
        "0",
        "f",
        "j",
        "sleep",
        "0.095",
        "keyup",
        "j",
        "keyup",
        "f",
        "sleep",
        "0.3",
      );
    } finally {
      keyTool("keyup", "j", "keyup", "f");
    }
    assert.match(await text(".take-meter"), /4 次按键/);
    await click(action("take-stop"));
    await until(() => present(review), "finish and retain a partial recording");
    assert.ok(await pause());
    await click(review);
    await until(() => present(apply + ":enabled"), "review recorded gestures");
    const details = await text(".take-results");
    assert.match(details, /4 次按键.*3 组/);
    const counts = await js(
      'return Array.from(document.querySelectorAll(".excerpt div span:first-of-type"),el=>parseInt(el.innerText,10))',
    );
    assert.equal(counts.length, 2);
    const copy = await js(
      'return document.querySelectorAll(".excerpt")[1].innerText',
    );
    assert.match(copy, /1 双押/);
    assert.match(copy, /1 长按/);
    assert.equal(await count(), original);
    await screenshot("record-review");
    assert.match(await text('[data-side="after"]'), /录入/);
    await click('[data-side="after"]');
    await until(
      () =>
        js(
          'const player=document.querySelector(".trial-audio audio");return player&&!player.paused&&player.currentTime>0.05;',
        ),
      "play recorded hit cues",
    );
    assert.ok(await pause());
    await click(action("take-edit"));
    assert.ok(!(await present(apply)));
    assert.ok(await present(review));
    await click(review);
    await until(() => present(apply + ":enabled"), "restage the exact take");
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 570 });
    assert.ok(
      await js(
        'const w=document.querySelector(".modal");return w.scrollWidth<=w.clientWidth+1&&w.querySelector("footer").getBoundingClientRect().bottom<=innerHeight',
      ),
    );
    await screenshot("record-compact");
    await click(apply);
    const expected = original - counts[0] + counts[1];
    await until(
      async () =>
        !(await present(".modal")) &&
        (await present('[aria-label="撤销"]:enabled')),
      "accept one edit",
    );
    assert.ok(
      await js(
        "return window.takePlayer.paused&&!window.takePlayer.hasAttribute('src')",
      ),
    );
    assert.equal(await count(), expected);
    await click('[aria-label="撤销"]');
    await until(
      async () =>
        (await present('[aria-label="重做"]:enabled')) &&
        (await count()) === original,
      "undo take",
    );
    assert.ok(
      await js(`
       const node=document.querySelector('[aria-label="重做"]');
       const box=node.getBoundingClientRect();
       return node.contains(document.elementFromPoint(box.x+box.width/2,box.y+box.height/2));
    `),
      "confirmation blocks redo in the compact window",
    );
    await click('[aria-label="重做"]');
    await until(
      async () =>
        !(await present('[aria-label="重做"]:enabled')) &&
        (await count()) === expected,
      "redo take",
    );
    console.log(
      "Key press, blur, slower media time, hold, cross tap, chord, audition, partial replacement and undo OK",
    );
  },
);
