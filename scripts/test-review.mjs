import assert from "node:assert/strict";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({ send, js, click, present, until, text, screenshot, key }) => {
    const row = '.report[data-level="3"]';
    const open = async () => {
      await click(".commandbar .primary");
      await until(() => present(row), "preflight three levels");
    };
    const jump = async (action, level = 3) => {
      const selector =
        '.report[data-level="' + level + '"] [data-action="' + action + '"]';
      const target = await js(
        "return document.querySelector(arguments[0]).dataset.time",
        selector,
      );
      await click(selector);
      await until(
        async () =>
          !(await present(".modal")) &&
          (await text(".clock")).startsWith(target),
        "jump to " + action,
      );
      assert.match(
        await text(".editor-head [aria-pressed=true]"),
        [/简单/, /困难/, /大师/][level - 1],
      );
    };
    await open();
    assert.equal(
      await js("return document.querySelectorAll('.report').length"),
      3,
    );
    assert.ok(
      await js(
        "return [...document.querySelectorAll('.report')].every(row=>row.querySelectorAll('rect').length>=16)",
      ),
    );
    await screenshot("review");
    await click(row + " .expand");
    await until(
      () => present(row + " .chart-details:not([hidden])"),
      "chart details",
    );
    const more = await text(row + " .chart-details");
    assert.match(more, /跨轨点按/);
    assert.match(more, /最长快段/);
    await js("document.querySelector('.review-charts').scrollTop=10000");
    await screenshot("workload");
    await jump("dense");
    assert.ok(
      !(await present(".commandbar .dot")),
      "navigation dirtied the project",
    );
    await open();
    await jump("lane", 1);
    await click(".tabbar button:nth-child(2)");
    await js(`
     const input=document.querySelector('[role=tabpanel]:not([hidden]) input[type=number]');
     Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,"2.5");
     input.dispatchEvent(new Event("input",{bubbles:true}));
  `);
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    await open();
    assert.match(await text(".review-intro"), /00:29\.500/);
    assert.ok(await present(".trim-count"));
    assert.ok(
      await js(`
    const modal=document.querySelector(".modal");
    return modal.scrollWidth<=modal.clientWidth && modal.scrollHeight<=modal.clientHeight+1 &&
      modal.querySelector("footer").getBoundingClientRect().bottom<=innerHeight;
  `),
      "footer must remain visible even when the reports scroll",
    );
    await screenshot("review-compact");
    await js("document.querySelector('.density').focus()");
    await key("\uE011"); // Home = cropped time zero
    await key("\uE014"); // ArrowRight = one bin
    await key("\uE007"); // Enter
    await until(
      async () => (await text(".clock")).startsWith("00:04.500"),
      "cropped density to original timestamp",
    );
    assert.equal(await present(".modal"), false);
    await open();
    await jump("peak", 2);
    await open();
    await jump("rest", 3);
    console.log(
      "Density, lane pressure, run, gap, compact footer and cropped seek OK",
    );
  },
);
