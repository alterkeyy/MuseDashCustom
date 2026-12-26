// Linux WebKitGTK integration test against the packaged app. Use a private Xvfb display.
import assert from "node:assert/strict";
import { spawn, execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync, existsSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
assert.ok(
  process.env.XAUTHORITY?.includes("xvfb-run."),
  "Only run inside xvfb-run",
);
const folder = mkdtempSync(join(tmpdir(), "studio-ui-"));
const binary = resolve(
  process.argv[2] || "src-tauri/target/release/musedash-studio",
);
const cli = join(resolve(binary, ".."), "mdc");
const socket = createServer();
await new Promise((done) => socket.listen(0, "127.0.0.1", done));
const port = socket.address().port;
await new Promise((done) => socket.close(done));
console.log("Test workspace", folder);
const driver = spawn(
  "WebKitWebDriver",
  ["--host=127.0.0.1", "--port=" + port],
  {
    stdio: "inherit",
    env: {
      ...process.env,
      TAURI_WEBVIEW_AUTOMATION: "true",
      GDK_BACKEND: "x11",
      GSETTINGS_BACKEND: "memory",
      GTK_USE_PORTAL: "0",
      WEBKIT_DISABLE_DMABUF_RENDERER: "1",
      GST_AUDIO_SINK: "fakesink",
      ALSOFT_DRIVERS: "null",
      XDG_DATA_HOME: folder,
      XDG_CACHE_HOME: folder,
      XDG_CONFIG_HOME: folder,
    },
  },
);
let session = "";
async function send(path, data, method = data === undefined ? "GET" : "POST") {
  const response = await fetch("http://127.0.0.1:" + port + session + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
    signal: AbortSignal.timeout(35000),
  });
  const { value } = await response.json();
  if (!response.ok) throw new Error(JSON.stringify(value));
  return value;
}
const js = (script, ...args) => send("/execute/sync", { script, args });
async function until(test, label) {
  const deadline = Date.now() + 25000;
  while (Date.now() < deadline) {
    if (await test()) return;
    await wait(100);
  }
  throw new Error("Timeout: " + label);
}
async function screenshot(file) {
  const data = await send("/screenshot");
  writeFileSync(join(folder, file + ".png"), Buffer.from(data, "base64"));
}
try {
  await until(
    () =>
      send("/status").then(
        (v) => v.ready,
        () => false,
      ),
    "driver",
  );
  const response = await send("/session", {
    capabilities: {
      alwaysMatch: { "webkitgtk:browserOptions": { binary, args: [] } },
    },
  });
  session = "/session/" + response.sessionId;
  console.log("WebKit session", response.capabilities.browserVersion);
  await until(
    () =>
      js(
        "return !!document.querySelector('.editor')&&!document.querySelector('.busy')",
      ),
    "open Orbit",
  );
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

  assert.equal(
    await js('return document.querySelector("h1").innerText'),
    "Orbit",
  );
  const click = async (selector) => {
    const elem = await send("/element", {
      using: "css selector",
      value: selector,
    });
    return send("/element/" + Object.values(elem)[0] + "/click", {});
  };
  const text = (selector) =>
    js(
      "return document.querySelector(arguments[0])?.innerText || ''",
      selector,
    );
  const present = (selector) =>
    js("return !!document.querySelector(arguments[0])", selector);
  const press = (key, ctrlKey = false) =>
    js(
      "window.dispatchEvent(new KeyboardEvent('keydown',{key:arguments[0],code:arguments[0],ctrlKey:arguments[1]}))",
      key,
      ctrlKey,
    );
  const count = async () => parseInt(await text(".count"), 10);
  const initial = await count();
  const first = await js(
    'return document.querySelector(".timeline canvas").getBoundingClientRect().height',
  );
  assert.ok(first > 100, "layout height");
  console.log("Orbit", initial, "gestures at height", first);
  // Use the native pointer input path, including setPointerCapture during a drag.
  const [from, to, y] = await js(`
    const brush=document.querySelector('[aria-label="音符画笔"]');
    brush.value='0F';brush.dispatchEvent(new Event("change",{bubbles:true}));
    const r=document.querySelector(".timeline canvas").getBoundingClientRect();
    const x=t=>Math.round(r.left+24+t*(r.width-48)/8);
    return [x(.125),x(.375),Math.round(r.top+30+(r.height-30)/4)];
  `);
  const move = (x) => ({
    type: "pointerMove",
    duration: 100,
    origin: "viewport",
    x,
    y,
  });
  await send("/actions", {
    actions: [
      {
        type: "pointer",
        id: "mouse",
        parameters: { pointerType: "mouse" },
        actions: [
          move(from),
          { type: "pointerDown", button: 0 },
          move(to),
          { type: "pointerUp", button: 0 },
        ],
      },
    ],
  });
  await until(
    async () => (await count()) === initial + 1,
    "drag to draw a hold",
  );
  assert.match(await text(".selection"), /长按.*00:00.125.*00:00.375/);
  await click('[aria-label="撤销"]');
  await until(async () => (await count()) === initial, "undo entire hold");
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
  await click("[role=tabpanel] button.wide");
  await until(() => present("audio"), "render preview");
  await until(
    () => js("return document.querySelector('audio').readyState>=2"),
    "decode preview",
  );
  console.log(
    "Preview duration",
    await js("return document.querySelector('audio').duration"),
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
  const chooseFile = async (selector, path) => {
    await click(selector);
    const tool = (...args) =>
      execFileSync("xdotool", args, {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "ignore"],
      }).trim();
    let id;
    await until(() => {
      try {
        id = tool(
          "search",
          "--onlyvisible",
          "--name",
          "保存 MD|选择音视频|保存 OGG|选择要打包的谱面",
        )
          .split("\n")
          .pop();
        return !!id;
      } catch {
        return false;
      }
    }, "native file dialog");
    tool("windowfocus", "--sync", id);
    tool("key", "--clearmodifiers", "ctrl+l");
    tool("key", "--clearmodifiers", "ctrl+a");
    tool("type", "--delay", "4", path);
    await wait(350); // allow GtkFileChooser to finish path completion
    tool("key", "Return");
    await wait(420);
    if (selector === "button.open" || selector === ".modal .wide") {
      try {
        if (
          tool(
            "search",
            "--onlyvisible",
            "--name",
            "选择音视频|选择要打包的谱面",
          ).includes(id)
        ) {
          tool("key", "Return");
        }
      } catch {}
    }
  };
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
    JSON.parse(execFileSync(cli, ["check", target, "--deep", "--json"])).title,
  );
  const project = join(folder, "sample.mdc");
  await chooseFile(".commandbar button:nth-child(3)", project);
  await until(() => existsSync(project), "save project");
  await until(async () => !(await present(".commandbar .dot")), "clean state");
  const bad = join(folder, "invalid.mdc");
  writeFileSync(bad, "bad");
  await chooseFile("button.open", bad);
  await until(
    () => js('return document.querySelector("[data-type=error]")!==null'),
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
  await until(() => present(".modal footer .primary:enabled"), "album chosen");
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
      await js('return document.querySelectorAll(".limit-list button").length'),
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
} catch (e) {
  if (session) {
    console.log(
      await js(
        "return [location.href,document.body.innerText.slice(0,1000)]",
      ).catch(() => null),
    );
    await screenshot("failed").catch(() => {});
  }
  throw e;
} finally {
  if (session) await send("", undefined, "DELETE").catch(() => {});
  driver.kill();
}
