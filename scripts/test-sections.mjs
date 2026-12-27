import assert from "node:assert/strict";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({ click, js, until, present, text, value, screenshot }) => {
    await click(".tabbar button:nth-child(4)");
    const selector = '[aria-label="筛选段落"]';
    await until(() => present(selector), "section map ready");
    await value(selector, "repeat");
    const second = '[data-section="4000"]';
    await until(() => present(second), "recurring rhythmic motif");
    await click(second);
    await until(
      () => present(second + '[aria-pressed="true"]'),
      "section set as A/B",
    );
    await screenshot("structure");
    await click('[data-action="align-region"]');
    await until(() => present(".anchor-line input"), "anchor controls");
    assert.match(await text(".anchor-line"), /00:06.000/);
    await click('.anchor-line input[type="checkbox"]');
    assert.equal(
      await js(
        'return document.querySelector(".anchor-line input[type=number]").valueAsNumber',
      ),
      6000,
    );
    await value('.anchor-line input[type="number"]', 6030);
    await click('[data-action="align-preview"]');
    await until(
      () => present('[data-action="align-accept"]:enabled'),
      "custom phase preview",
    );
    await screenshot("anchor");
    await click('.modal [aria-label="关闭"]');
    await click(".tabbar button:nth-child(3)");
    await click('[data-action="level-trial"]');
    await until(() => present('[aria-label="试编风格"]'), "trial controls");
    await value('[aria-label="试编风格"]', "structure");
    await click('[data-action="preview"]');
    await until(
      () => present('[data-action="accept"]:enabled'),
      "response style",
    );
    assert.match(await text(".delta"), /换轨/);
    await click('[data-action="accept"]');
    await until(() => present('[aria-label="撤销"]:enabled'), "accepted");
    await click('[aria-label="撤销"]');
    await until(() => present('[aria-label="重做"]:enabled'), "undo");
    console.log(
      "Recurring section, strong beat hint, anchor phase and variation undo OK",
    );
  },
);
