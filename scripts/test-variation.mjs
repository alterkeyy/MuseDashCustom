// Trial only changes the currently reviewed difficulty and only on acceptance.
import assert from "node:assert/strict";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({ send, click, js, until, present, text, count, screenshot }) => {
    const preview = '[data-action="preview"]',
      apply = '[data-action="accept"]';
    const trial = ".modal[data-panel=trial]";
    const value = async (selector, value) =>
      js(
        `
    const node=document.querySelector(arguments[0]);
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(node),"value").set.call(node,arguments[1]);
    node.dispatchEvent(new Event(node instanceof HTMLSelectElement?"change":"input",{bubbles:true}));
 `,
        selector,
        String(value),
      );
    const settings = async () => {
      await value('[aria-label="试编风格"]', "alternate");
      await value('[aria-label="试编密度"]', 60);
      await value('[aria-label="试编玩法"]', "basic");
    };
    const original = await count();
    await click(".tabbar button:nth-child(3)");
    await click('[data-action="level-trial"]');
    await until(() => present(trial), "level trial");
    await click(preview);
    await until(
      async () => (await text(".delta")).includes("没有变化"),
      "identical preview",
    );
    assert.ok(await present(apply + ":disabled"));
    await settings();
    await click(preview);
    await until(() => present(apply + ":enabled"), "alternate preview");
    await screenshot("trial-level");
    await js(`
      window.trialPlayer=document.querySelector(".trial-audio audio");
      window.revoked=[];
      window.releaseURL=URL.revokeObjectURL;
      URL.revokeObjectURL=(url)=>{window.revoked.push(url);window.releaseURL.call(URL,url)};
    `);
    async function listen(side) {
      await click('[data-side="' + side + '"]');
      await until(
        () =>
          js(
            `
        const active=document.querySelector('[data-side="'+arguments[0]+'"][aria-pressed=true]');
        return !!active && !window.trialPlayer.paused && window.trialPlayer.currentTime>0.1 &&
          Math.abs(window.trialPlayer.duration-8)<0.08;
      `,
            side,
          ),
        "listen to " + side,
      );
      return js("return window.trialPlayer.src");
    }
    const a = await listen("before");
    assert.ok(
      await js(`
      const cues=[...document.querySelectorAll(".trial-cursor")].map(node=>node.getAttribute("transform"));
      return cues.length===2 && cues[0]===cues[1] && !cues[0].startsWith("translate(-10");
    `),
      "the preview rows should share a live playhead",
    );
    const b = await listen("after");
    assert.notEqual(a, b);
    await screenshot("trial-sound");
    assert.equal(
      await listen("before"),
      a,
      "switch should reuse the original clip",
    );
    await value('[aria-label="试编密度"]', 65);
    await until(
      () =>
        js(
          "return window.trialPlayer.paused && !window.trialPlayer.hasAttribute('src') && window.revoked.length===2",
        ),
      "release both clips",
    );
    await js(
      "URL.revokeObjectURL=window.releaseURL; delete window.trialPlayer;delete window.releaseURL;delete window.revoked",
    );
    console.log(
      "Decoded and switched both local excerpts, then released URLs OK",
    );
    assert.ok(
      await present(apply + ":disabled"),
      "stale proposal can still apply",
    );
    await click(".modal footer button:first-child");
    assert.equal(await count(), original);
    assert.ok(!(await present(".commandbar .dot")));
    assert.ok(
      await present('[aria-label="撤销"]:disabled'),
      "opening and closing a proposal added history",
    );

    await click(".tabbar button:nth-child(4)");
    const panel = "[role=tabpanel]:not([hidden])";
    const mark = async (which, second) => {
      await value(panel + " input[type=number]", second);
      await click(panel + " section:first-child .actions button");
      await until(
        async () =>
          (await text(".clock")).startsWith(
            "00:" + String(second).padStart(2, "0") + ".000",
          ),
        "move to marker",
      );
      await click(
        panel +
          " section:nth-child(2) .actions button:nth-child(" +
          which +
          ")",
      );
    };
    await mark(1, 8);
    await mark(2, 20);
    await click('[data-action="region-trial"]');
    await until(() => present(trial), "selected trial");
    assert.match(await text(".trial-intro"), /00:08.000.*00:20.000/);
    await settings();
    await click(preview);
    await until(() => present(apply + ":enabled"), "region preview");
    const [before, after] = await js(
      'return Array.from(document.querySelectorAll(".excerpt div span:first-of-type"),el=>parseInt(el.innerText,10))',
    );
    const expected = original - before + after;
    assert.ok(Number.isFinite(expected));
    await screenshot("trial-selection");
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    assert.ok(
      await js(`
 const panel=document.querySelector(".modal");
 return panel.scrollWidth<=panel.clientWidth&&panel.scrollHeight<=panel.clientHeight+1&&panel.querySelector("footer").getBoundingClientRect().bottom<=innerHeight;
 `),
    );
    await screenshot("trial-compact");
    await click(apply);
    await until(
      async () =>
        !(await present(".modal")) &&
        (await present('[aria-label="撤销"]:enabled')),
      "accept proposal",
    );
    assert.equal(await count(), expected);
    assert.ok(!(await present(".tabbar .dot")));
    await click('[aria-label="撤销"]');
    await until(
      async () =>
        (await present('[aria-label="重做"]:enabled')) &&
        (await count()) === original,
      "single undo",
    );
    await click('[aria-label="重做"]');
    await until(async () => (await count()) === expected, "single redo");
    console.log(
      "Trial, discard, stale state, excerpt, confirm and undo OK",
      original,
      expected,
    );
  },
);
