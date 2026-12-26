// Check actual element geometry at the desktop minimum and either side of the
// CSS breakpoints. The monitor size is supplied by a dedicated Xvfb server.
import assert from "node:assert/strict";
import { withStudio } from "./webkit-driver.mjs";

function layout() {
  const get = (selector) => document.querySelector(selector);
  const issues = [];
  if (
    document.scrollingElement.scrollHeight > innerHeight ||
    window.scrollY !== 0
  )
    issues.push([
      "root moved",
      window.scrollY,
      document.scrollingElement.scrollHeight,
      innerHeight,
    ]);
  for (const selector of [
    ".appbar",
    ".commandbar",
    ".transport",
    ".sound",
    ".editor-head",
    ".tools",
    ".selection",
    ".tabbar",
    ".status",
    ".inspector [role=tabpanel]:not([hidden])",
  ]) {
    const el = get(selector);
    if (!el) continue;
    if (el.scrollWidth > el.clientWidth + 1)
      issues.push([
        selector,
        "horizontal overflow",
        el.scrollWidth,
        el.clientWidth,
      ]);
  }
  const panel = get(".inspector [role=tabpanel]:not([hidden])");
  for (const el of panel.querySelectorAll(
    "section,button,.actions,.range-tools",
  )) {
    if (el.scrollWidth > el.clientWidth + 1) {
      issues.push([
        el.className || el.tagName,
        el.textContent.slice(0, 18),
        el.scrollWidth,
        el.clientWidth,
      ]);
    }
  }
  const bounds = (selector) => get(selector).getBoundingClientRect();
  const left = bounds(".transport");
  const slider = bounds(".sound input");
  if (slider.right > left.right + 1 || slider.left < bounds(".player").right)
    issues.push(["volume", slider.left, slider.right, left.right]);
  const area = get(".timeline canvas");
  const { width, height } = area.getBoundingClientRect();
  if (height < 100 || width < 300) issues.push(["small canvas", width, height]);
  if (
    Math.abs(area.width - width * devicePixelRatio) > 1 ||
    Math.abs(area.height - height * devicePixelRatio) > 1
  )
    issues.push([
      "backing store",
      area.width,
      area.height,
      devicePixelRatio,
      width,
      height,
    ]);
  return { issues, viewport: [innerWidth, innerHeight], dpr: devicePixelRatio };
}

await withStudio(
  async ({ js, send, until, click, press, screenshot, present, text }) => {
    const dpr = await js("return devicePixelRatio");
    const windows = [
      [780, 560],
      [800, 580],
      [860, 700],
      [861, 701],
      [1040, 740],
      [1041, 740],
      [1280, 820],
    ];
    if (dpr === 1) windows.push([1920, 1080]);
    const checks = [];
    async function check(page) {
      await send("/execute/async", {
        script:
          "const done=arguments[0]; requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>done(true))))",
        args: [],
      });
      const result = await js("return (" + layout.toString() + ")()");
      checks.push({ ...result, page });
    }
    await press("ArrowRight");
    await until(() => present('[aria-label="删除"]'), "selected note");
    for (const [width, height] of windows) {
      await send("/window/rect", { x: 0, y: 0, width, height });
      await until(
        () =>
          js(
            "return innerWidth===arguments[0]&&innerHeight===arguments[1]",
            width,
            height,
          ),
        "resize " + width,
      );
      await check("歌曲");
      if (width === 780 || width === 1280 || width === 1920)
        await screenshot("layout-" + width);
    }
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    for (let i = 2; i <= 4; i++) {
      await click(".tabbar button:nth-child(" + i + ")");
      await check("tab-" + i);
    }
    const entry = '[aria-label="书签名"]';
    await js(
      `
      const field=document.querySelector(arguments[0]);
      field.focus();
      field.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:true,isComposing:true}));
    `,
      entry,
    );
    assert.ok(
      !(await present(".mark")),
      "confirming IME text added a bookmark",
    );
    await js(
      `
      const field=document.querySelector(arguments[0]);
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(field,"循环前的过渡段".repeat(7));
      field.dispatchEvent(new Event("input",{bubbles:true}));
    `,
      entry,
    );
    await click(entry + " + button");
    await until(() => present(".mark"), "add a long bookmark");
    await check("long-bookmark");
    await screenshot("bookmark");
    const original = await text(".mark");
    await click(entry + " + button");
    assert.equal(
      await text(".mark"),
      original,
      "blank duplicate overwrote the name",
    );
    await click('[aria-label="重命名书签"]');
    const rename = '[aria-label="书签新名称"]';
    await until(() => present(rename), "edit bookmark");
    await js(
      `
      const field=document.querySelector(arguments[0]);
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(field,"副歌入口");
      field.dispatchEvent(new Event("input",{bubbles:true}));
    `,
      rename,
    );
    await click('[aria-label="确认改名"]');
    await until(
      async () => (await text(".mark")).includes("副歌入口"),
      "rename",
    );
    await click('[aria-label="删除书签"]');
    await until(async () => !(await present(".mark")), "remove bookmark");
    await click('[aria-label="撤销删除书签"]');
    await until(
      async () => (await text(".mark")).includes("副歌入口"),
      "restore renamed bookmark",
    );
    const errors = checks.filter((c) => c.issues.length);
    if (errors.length) console.log(JSON.stringify(errors));
    assert.equal(errors.length, 0, "layout failures");
    console.log("Checked", checks.length, "window layouts at scale", dpr, "OK");
  },
);
