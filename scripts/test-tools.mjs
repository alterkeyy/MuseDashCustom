import assert from "node:assert/strict";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({ send, js, until, click, present, text, screenshot }) => {
    const key = async (...keys) =>
      send("/actions", {
        actions: [
          {
            type: "key",
            id: "keyboard",
            actions: [
              ...keys.map((value) => ({ type: "keyDown", value })),
              ...keys.toReversed().map((value) => ({ type: "keyUp", value })),
            ],
          },
        ],
      });
    const ctrl = "\uE009",
      escape = "\uE00C",
      enter = "\uE007",
      down = "\uE015";
    const toolInput = ".palette [cmdk-input]";
    const selected = ".palette [cmdk-item][aria-selected=true]";
    async function search(value) {
      await js(
        `
      const input=document.querySelector(arguments[0]);
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(input,arguments[1]);
      input.dispatchEvent(new Event("input",{bubbles:true}));
    `,
        toolInput,
        value,
      );
    }
    const tools = async () => {
      await key(ctrl, "k");
      await until(
        () =>
          js("return document.activeElement.matches(arguments[0])", toolInput),
        "command input focus",
      );
    };
    await tools();
    await until(() => present(selected), "active command");
    const initial = await text(selected);
    await key(down);
    await until(
      async () => (await text(selected)) !== initial,
      "arrow navigation",
    );
    await screenshot("tools");
    await search("no_such_action_321");
    await until(() => present(".palette [cmdk-empty]"), "unknown query");
    await search("长按");
    await until(
      () => present('[data-tool="arrange"]'),
      "match Chinese keywords",
    );
    await click('[data-tool="arrange"]');
    await until(() => present(".checks"), "open arrangement from search");
    await js("document.querySelector('.tabbar [aria-selected=true]').focus()");
    await key("\uE014");
    await until(
      async () => (await text(".tabbar [aria-selected=true]")).includes("定位"),
      "arrow moves tab focus",
    );
    assert.ok(
      !(await present('[aria-label="删除"]')),
      "tab navigation also selected a note",
    );
    await tools();
    await search("ffmpeg");
    await until(
      async () => (await text(selected)).includes("运行环境检查"),
      "FFmpeg command",
    );
    await key(enter);
    await until(() => present(".diagnosis"), "execute selected command");
    await key(escape);
    await until(async () => !(await present(".modal")), "close report");
    await key(ctrl, "/");
    await until(() => present(".key-sections"), "shortcut list");
    await screenshot("keyboard");
    await key(escape);
    await until(async () => !(await present(".modal")), "close keyboard");
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    await tools();
    await search("guIde");
    await until(
      async () => (await text(selected)).includes("校对音频"),
      "case-insensitive alias",
    );
    await screenshot("tools-compact");
    const fit = await js(`
    const panel=document.querySelector(".modal");
    const rect=panel.getBoundingClientRect();
    return rect.top>=0 && rect.bottom<=innerHeight &&
      panel.scrollWidth<=panel.clientWidth && panel.scrollHeight<=panel.clientHeight+1;
  `);
    assert.ok(fit, "palette must fit the smallest supported window");
    await key(escape);
    await until(async () => !(await present(".modal")), "close search");
    await js("document.querySelector('.commandbar .open').focus()");
    await until(() => present("[role=tooltip]"), "keyboard hint");
    assert.match(await text("[role=tooltip]"), /Ctrl O/);
    await key(escape);
    assert.ok(!(await present(".commandbar .dot")));
    console.log(
      "Search, keyboard navigation, compact tools and focus hints OK",
    );
  },
);
