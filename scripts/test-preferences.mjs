// Preferences belong only to the isolated WebKitGTK profile.
import assert from "node:assert/strict";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    js,
    click,
    until,
    present,
    text,
    screenshot,
    press,
    send,
    key,
    count,
  }) => {
    const open = '[aria-label="偏好设置"]';
    const panel = '.modal[data-panel="preferences"]';
    const choice = (value) => '[data-choice="' + value + '"]';
    const save = '[data-action="save-settings"]';
    const storage = () =>
      js('return localStorage.getItem("studio.appearance.v1")');
    const scheme = (desired) =>
      js(
        "return document.documentElement.dataset.theme===arguments[0]&&getComputedStyle(document.documentElement).colorScheme===arguments[0]",
        desired,
      );
    const value = (selector, v) =>
      js(
        `
   const field=document.querySelector(arguments[0]);
   Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field),"value").set.call(field,arguments[1]);
   field.dispatchEvent(new Event(field instanceof HTMLSelectElement?"change":"input",{bubbles:true}));
 `,
        selector,
        String(v),
      );
    const selected = () =>
      js("return document.querySelector('[aria-label=\"网格吸附\"]').value");
    const painted = (color) =>
      js(
        `
   const canvas=document.querySelector(".timeline canvas");
   const data=canvas.getContext("2d").getImageData(0,0,canvas.width,canvas.height).data;
   const [r,g,b]=arguments[0];
   for(let i=0;i<data.length;i+=4)if(data[i]===r&&data[i+1]===g&&data[i+2]===b&&data[i+3]===255)return true;
   return false;
 `,
        color,
      );
    const clean = async () => assert.ok(!(await present(".commandbar .dot")));
    const initial = await count();
    assert.equal(await storage(), null);
    await until(() => scheme("dark"), "original theme");
    assert.ok(await painted([105, 230, 204]));
    await press("Comma", true);
    await until(() => present(panel), "keyboard preferences");
    await screenshot("prefs-night");
    await click(choice("light"));
    await until(() => scheme("light"), "live day preview");
    assert.ok(await painted([0, 115, 99]), "waveform colors stale");
    await click('.modal button[aria-label="关闭"]');
    await until(() => scheme("dark"), "cancel restores dark");
    assert.equal(await storage(), null);

    await click(open);
    await until(() => present(panel), "settings from button");
    await click(choice("system"));
    const platform = await js(
      'return matchMedia("(prefers-color-scheme: light)").matches',
    );
    await until(() => scheme(platform ? "light" : "dark"), "follow system");
    await click(choice("light"));
    await value('[aria-label="默认网格吸附"]', 3);
    await value('[aria-label="初始视野"]', 4);
    await value('[aria-label="跟拍按键"]', "DK");
    await click('[aria-label="对调上下轨按键"]');
    await click(".preferences-body section:first-child .tick input");
    await until(
      async () => (await text(".binding-result")).includes("K"),
      "live mapping",
    );
    await screenshot("prefs-day");
    await click(save);
    await until(
      async () =>
        (await selected()) === "3" && (await text(".zoom span")) === "4 秒",
      "timeline preferences",
    );
    assert.deepEqual(JSON.parse(await storage()), {
      theme: "light",
      keys: "DK",
      reverse: true,
      reduceMotion: true,
      snap: 3,
      span: 4,
    });
    await clean();
    await screenshot("editor-day");
    // A real reload re-creates React, its player and its preference context.
    await send("/refresh", {});
    await until(() => present(".editor"), "editor after reload");
    await until(() => scheme("light"), "persisted theme");
    assert.equal(await selected(), "3");
    assert.equal(
      await js("return document.documentElement.dataset.motion"),
      "reduced",
    );
    assert.equal(await count(), initial);
    await clean();

    await click(".commandbar .primary");
    await until(() => present(".report"), "day preflight");
    await screenshot("review-day");
    await key("\uE00C");
    await until(async () => !(await present(".modal")), "close preflight");
    await click(".tabbar button:nth-child(4)");
    const page = "[role=tabpanel]:not([hidden])";
    for (const [idx, t] of [
      [1, 1],
      [2, 6],
    ]) {
      await value(page + " input[type=number]", t);
      await click(page + " section:first-child .actions button");
      await until(
        async () => (await text(".clock")).startsWith("00:0" + t + ".000"),
        "locate marker",
      );
      await click(
        page + " section:nth-child(2) .actions button:nth-child(" + idx + ")",
      );
    }
    await click('[data-action="record-region"]');
    await until(
      () => present('[data-action="take-start"]:enabled'),
      "recording options",
    );
    assert.equal(
      await js(
        "return document.querySelector('[aria-label=\"录入吸附\"]').value",
      ),
      "3",
    );
    assert.match(await text('[data-lane="11"]'), /K/);
    assert.match(await text('[data-lane="12"]'), /D/);
    await click('[data-action="take-start"]');
    await until(
      () => present('.take-console[data-phase="live"]'),
      "custom recording",
    );
    await key("f");
    await key("k");
    await key("d");
    await until(
      async () => (await text(".take-meter")).includes("2 次按键"),
      "only assigned keys",
    );
    await screenshot("record-day");
    await key("\uE00C");
    await until(async () => !(await present(".modal")), "cancel recording");
    assert.equal(await count(), initial);

    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    await click(open);
    await until(() => present(panel), "compact preferences");
    assert.ok(
      await js(`
    const p=document.querySelector(".preferences-body");
    return p.clientWidth+1>=p.scrollWidth&&document.querySelector(".modal footer").getBoundingClientRect().bottom<=innerHeight;
 `),
    );
    assert.ok(
      await js(
        "const fields=document.querySelector('.pick-keys');return fields.getBoundingClientRect().bottom<=document.querySelector('.modal footer').getBoundingClientRect().top;",
      ),
      "last controls clipped at minimum window height",
    );
    await screenshot("prefs-compact");
    await click('[data-action="reset-settings"]');
    await click(save);
    await until(() => scheme("dark"), "restore initial theme");
    assert.equal(await selected(), "4");
    assert.equal(await text(".zoom span"), "8 秒");
    const saved = await storage();
    await js(
      "window.storeMethod=Storage.prototype.setItem;Storage.prototype.setItem=()=>{throw new DOMException('Full','QuotaExceededError')};",
    );
    try {
      await click(open);
      await until(() => present(panel), "preferences when storage unavailable");
      await click(choice("light"));
      await click(save);
      await until(() => scheme("light"), "session preference applied");
      await until(
        async () =>
          (await text("[data-sonner-toaster]")).includes("仅对本次会话生效"),
        "session-only notice",
      );
      assert.equal(await storage(), saved);
    } finally {
      await js(
        "Storage.prototype.setItem=window.storeMethod;delete window.storeMethod",
      );
    }
    console.log(
      "Theme preview, cancellation, persistence, waveform palette, swapped keys and reset OK",
    );
  },
);
