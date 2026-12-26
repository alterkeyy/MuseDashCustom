// Integration test against a real Tauri window using the OS file chooser.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    folder,
    cli,
    send,
    js,
    until,
    screenshot,
    click,
    text,
    present,
    press,
    count,
    chooseFile,
  }) => {
    await until(() => presentBarCount(), "read-only capacity probe");
    function presentBarCount() {
      return js(
        'return document.querySelector(".bar-count")?.textContent.includes("16 / 999")',
      );
    }
    assert.equal(
      await js('return !!document.querySelector(".commandbar .dot")'),
      false,
      "background measurement marked a clean project dirty",
    );
    await screenshot("editor");
    assert.ok(await present('[aria-label="打开本地歌曲"]'));
    const volume = () =>
      js('return document.querySelector("[aria-label=音量]").valueAsNumber');
    await js(`
      const slider=document.querySelector("[aria-label=音量]");
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(slider,"0.42");
      slider.dispatchEvent(new Event("input",{bubbles:true}));
    `);
    await click(".mute");
    await until(async () => (await volume()) === 0, "mute");
    await press("KeyM");
    await until(
      async () => (await volume()) === 0.42,
      "unmute to previous volume",
    );
    assert.ok(
      !(await present(".commandbar .dot")),
      "monitor volume marked the project dirty",
    );

    assert.equal(
      await js('return document.querySelector("h1").innerText'),
      "Orbit",
    );
    const initial = await count();
    const first = await js(
      'return document.querySelector(".timeline canvas").getBoundingClientRect().height',
    );
    assert.ok(first > 100, "layout height");
    console.log("Orbit", initial, "gestures at height", first);
    // Use the native pointer input path, including setPointerCapture during a drag.
    const [from, to, y, doubleX, rulerY] = await js(`
    const brush=document.querySelector('[aria-label="音符画笔"]');
    brush.value='0F';brush.dispatchEvent(new Event("change",{bubbles:true}));
    const r=document.querySelector(".timeline canvas").getBoundingClientRect();
    const x=t=>Math.round(r.left+24+t*(r.width-48)/8);
    return [x(.125),x(.375),Math.round(r.top+30+(r.height-30)/4),x(1),Math.round(r.top+10)];
  `);
    const move = (x) => ({
      type: "pointerMove",
      duration: 100,
      origin: "viewport",
      x,
      y,
    });
    const gesture = (actions) =>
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
    const draw = (a, b) =>
      gesture([
        move(a),
        { type: "pointerDown", button: 0 },
        move(b),
        { type: "pointerUp", button: 0 },
      ]);
    await draw(from, to);
    await until(
      async () => (await count()) === initial + 1,
      "drag to draw a hold",
    );
    assert.match(await text(".selection"), /长按.*00:00.125.*00:00.375/);
    await draw(to, Math.round((from + to) / 2));
    await until(
      async () => (await text(".selection")).includes("00:00.250"),
      "resize the hold from its tail",
    );
    assert.equal(await count(), initial + 1);
    await click('[aria-label="撤销"]');
    await until(
      async () =>
        !(await present(".busy")) &&
        (await present('[aria-label="重做"]:enabled')),
      "undo hold resize",
    );
    await click('[aria-label="撤销"]');
    await until(async () => (await count()) === initial, "undo entire hold");
    await gesture([
      { ...move(doubleX), y: rulerY },
      { type: "pointerDown", button: 2 },
      { type: "pointerUp", button: 2 },
    ]);
    await until(async () => !(await present(".busy")), "ruler context click");
    assert.equal(
      await count(),
      initial,
      "ruler context click must not remove a double",
    );
    assert.ok(
      await present('[aria-label="撤销"]:disabled'),
      "ruler click created history",
    );
    await click(".tools .seg button:first-child");
    console.log("Native pointer hold OK");
    await click(".play");
    await until(
      async () => (await text(".clock")).slice(0, 5) !== "00:00",
      "playback clock",
    );
    const frames = await send("/execute/async", {
      script: `
    const done=arguments[0], dt=[];
    let previous=performance.now();
    function tick(){
      const now=performance.now();dt.push(now-previous);previous=now;
      if(dt.length<121)requestAnimationFrame(tick);
      else{dt.shift();dt.sort((a,b)=>a-b);done([dt[59],dt[113]])}
    }
    requestAnimationFrame(tick);
  `,
      args: [],
    });
    console.log("120 animation intervals, median and P95 ms", frames);
    await click(".play");
    await click('[aria-label="回到开头"]');
    await press("ArrowRight");
    await until(() => present('[aria-label="删除"]'), "select");
    await click('[aria-label="推后"]');
    await until(
      async () => (await text(".selection")).includes("00:00.510"),
      "nudge selection",
    );
    await click('[aria-label="删除"]');
    await until(async () => (await count()) === initial - 1, "delete");
    await click('[aria-label="撤销"]');
    await until(async () => (await count()) === initial, "undo");
    await click('[aria-label="重做"]');
    await until(async () => (await count()) === initial - 1, "redo");
    await click('[aria-label="撤销"]');
    await until(async () => (await count()) === initial, "restore");
    await click(".tabbar button:nth-child(4)");
    const region = "[role=tabpanel] section:nth-child(2)";
    await click('[aria-label="回到开头"]');
    await click(region + " .actions button:first-child");
    await press("ArrowRight");
    await until(
      async () => (await text(".clock")).startsWith("00:00.510"),
      "move to B",
    );
    await click(region + " .actions button:nth-child(2)");
    await until(
      () => present('.loop-toggle[aria-pressed="true"]'),
      "enable loop",
    );
    const marks = await text(region + " .actions");
    assert.match(marks, /00:00\.510/);
    await click(".play");
    const wrap = await send("/execute/async", {
      script: `
        const done=arguments[0],caption=document.querySelector(".clock time");
        const start=performance.now();
        let high=false;
        function tick(){
          const t=Number(caption.textContent.slice(3));
          if(high&&t<0.18)return done(true);
          if(t>0.25&&t<0.55)high=true;
          if(performance.now()-start>4500||t>0.8)return done(false);
          requestAnimationFrame(tick);
        }
        requestAnimationFrame(tick);
      `,
      args: [],
    });
    assert.ok(wrap, "A/B loop did not return to its start");
    await press("KeyL");
    await until(
      async () => (await text(".clock")).startsWith("00:01"),
      "play past B",
    );
    await click(".play");
    assert.equal(await text(region + " .actions"), marks);
    await click(".loop-toggle");
    await until(
      () => present('.loop-toggle[aria-pressed="true"]'),
      "restore loop",
    );
    console.log(
      "Volume, loop, and playback past B without clearing markers OK",
    );
    await click(region + " .pair button:first-child");
    await until(
      () => present(region + " .pair button:nth-child(2):enabled"),
      "copy region",
    );
    await click(region + " .pair button:nth-child(4)");
    await until(async () => (await count()) === initial - 1, "remove region");
    await click('[aria-label="回到开头"]');
    await click(region + " .pair button:nth-child(2)");
    await until(
      async () => (await count()) === initial,
      "restore region via paste",
    );
    await click(region + " .text");
    await click(".tabbar button:nth-child(3)");
    await until(() => present(".checks"), "arrangement tab");
    await screenshot("arrange");
    const offset = () =>
      js(
        'return document.querySelectorAll("[role=tabpanel] input[type=number]")[1].value',
      );
    await click('[aria-label="整体延后"]');
    await until(
      async () => (await offset()) === "10",
      "shift without regeneration",
    );
    assert.equal(await count(), initial);
    await click('[aria-label="撤销"]');
    await until(async () => (await offset()) === "0", "undo shift");
    console.log("Phrase copy, restore and global shift OK");
    await click(".checks input");
    await click("[role=tabpanel] .primary");
    await until(
      async () => !(await present(".busy")) && !(await present(".tabbar .dot")),
      "regenerate",
    );
    await click(".commandbar .primary");
    await until(() => present(".report"), "inspect");
    await screenshot("inspect");
    await click('button[aria-label="关闭"]');
    await click(".tabbar button:nth-child(2)");
    await click('[data-action="preview-mix"]');
    await until(
      () => present('.modal[data-panel="preview"] audio'),
      "render preview",
    );
    await until(
      () =>
        js(
          "return document.querySelector('.modal[data-panel=preview] audio').readyState>=2",
        ),
      "decode preview",
    );
    console.log(
      "Preview duration",
      await js(
        "return document.querySelector('.modal[data-panel=preview] audio').duration",
      ),
    );
    await click('button[aria-label="关闭"]');
    await click(".tabbar button:nth-child(1)");
    await send("/window/rect", { width: 800, height: 580, x: 0, y: 0 });
    await until(() => js("return window.innerWidth<=820"), "compact window");
    await screenshot("compact");
    assert.ok(
      await js(
        "return [...document.querySelectorAll('.tools,.editor-head,.appbar')].every(n=>n.clientWidth>=n.scrollWidth)",
      ),
      "toolbar clipped",
    );
    await send("/window/rect", { width: 1280, height: 820, x: 0, y: 0 });
    console.log("UI interaction OK");
    const recovery = join(folder, "draft.mdc");
    await click(".commandbar .text");
    await chooseFile('[data-tool="recover"]', recovery);
    await until(() => present(".recover"), "snapshot enabled");
    assert.ok(existsSync(recovery));
    assert.ok(
      await present(".commandbar .dot"),
      "snapshot must not clear dirty state",
    );
    await click(".commandbar .text");
    const guide = join(folder, "proof.ogg");
    await chooseFile('[data-tool="guide"]', guide);
    await until(() => existsSync(guide), "export guide");
    console.log("Guide and recovery OK");
    const target = join(folder, "orbit-test.mdm");
    await click(".commandbar .primary");
    await until(() => present(".report"), "inspect before export");
    await chooseFile(".modal footer .primary", target);
    await until(() => existsSync(target), "save album");
    console.log(
      "Exported",
      JSON.parse(execFileSync(cli, ["check", target, "--deep", "--json"]))
        .title,
    );
    // The system picker is given a fresh stem. Studio supplies the suffix.
    // Only our own fixture in this private test workspace is modified here.
    const stem = join(folder, "conflict");
    const conflict = stem + ".mdc";
    writeFileSync(conflict, "before");
    await chooseFile('.commandbar button[aria-label="保存工程"]', stem);
    await until(() => present(".modal .warn"), "app confirms existing project");
    writeFileSync(conflict, "external edit");
    await click(".modal .warn");
    await until(
      () => js('return document.body.innerText.includes("外部修改")'),
      "external change prevented",
    );
    assert.equal(readFileSync(conflict, "utf8"), "external edit");
    assert.ok(
      await present(".commandbar .dot"),
      "failed save must retain unsaved edits",
    );
    console.log("Stale overwrite refused, draft and external changes retained");
    const project = join(folder, "sample.mdc");
    await chooseFile('.commandbar button[aria-label="保存工程"]', project);
    await until(() => existsSync(project), "save project");
    await until(
      async () => !(await present(".commandbar .dot")),
      "clean state",
    );
    const bad = join(folder, "invalid.mdc");
    writeFileSync(bad, "bad");
    await chooseFile("button.open", bad);
    await until(
      () => js('return document.body.innerText.includes("损坏")'),
      "recover from failed open",
    );
    console.log("Bad file", await text("[data-type=error]"));
    assert.equal(await text("h1"), "Orbit");
    await chooseFile("button.open", target);
    await until(
      async () => (await text(".filename")) === "orbit-test.mdm",
      "open MDM",
    );
    assert.ok(
      !(await present(".recover")),
      "recovery belongs to only one project",
    );
    console.log("Native open, recovery and save OK");
    await click(".commandbar .text");
    await click('[data-tool="pack"]');
    await chooseFile(".modal .wide", target);
    await until(
      () => present(".modal footer .primary:enabled"),
      "album chosen",
    );
    const pack = join(folder, "collection.mdp");
    await chooseFile(".modal footer .primary", pack);
    await until(() => existsSync(pack), "save collection");
    await chooseFile("button.open", pack);
    await until(() => present(".modal .list button"), "pack list");
    await click(".modal .list button");
    await until(
      async () => !(await present(".modal")) && !(await present(".busy")),
      "reopen nested album",
    );
    assert.equal(await text(".filename"), "orbit-test.mdm");
    console.log("Pack and reopen OK");

    // Optional project generated by mdc with a 1,020 s track, BPM 240 and pulse 1.
    if (process.argv[3]) {
      const fixture = resolve(process.argv[3]);
      const limits = ".capacity-alert";
      await chooseFile("button.open", fixture);
      await until(() => present(limits), "long audio warning");
      assert.ok(
        !(await present(".commandbar .dot")),
        "warning changed the project",
      );
      await send("/window/rect", { x: 0, y: 0, width: 800, height: 580 });
      await click(limits);
      await until(() => present(".limit-list"), "capacity details");
      assert.equal(
        await js(
          'return document.querySelectorAll(".limit-list button").length',
        ),
        3,
      );
      assert.match(await text(".modal"), /998\.997/);
      await screenshot("overflow");
      await click(".limit-list button");
      await until(
        async () => (await text(".clock")).includes("16:39."),
        "jump to first overflow",
      );
      assert.ok(
        !(await present(".commandbar .dot")),
        "seeking changed the project",
      );
      await click(".commandbar .primary");
      await until(() => present(".limit-list"), "prevent oversized export");
      await click(".modal footer .primary");
      await until(
        async () => !(await present(".modal")) && !(await present(limits)),
        "apply suggested trim",
      );
      assert.ok(
        await present(".commandbar .dot"),
        "applying a trim must dirty the project",
      );
      await click(".commandbar .primary");
      await until(() => present(".report"), "new duration fits");
      assert.match(await text(".modal"), /16:38\.997/);
      await click('[aria-label="关闭"]');
      await click(".tabbar button:nth-child(2)");
      const endSelector = "[role=tabpanel] .pair label:nth-child(2) input";
      await until(() => present(endSelector), "trim fields");
      assert.equal(
        await js(
          "return document.querySelector(arguments[0]).value",
          endSelector,
        ),
        "998.997",
      );
      await js(
        `
      const input=document.querySelector(arguments[0]);
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(input,"0");
      input.dispatchEvent(new Event("input",{bubbles:true}));
    `,
        endSelector,
      );
      await until(
        () => present(limits),
        "restoring the full range restores the warning",
      );
      console.log("Capacity warning, seek, opt-in trim and restore OK");
    }
  },
);
