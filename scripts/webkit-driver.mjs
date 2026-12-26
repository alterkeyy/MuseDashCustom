// Linux WebKitGTK integration test against the packaged app. Use a private Xvfb display.
import assert from "node:assert/strict";
import { spawn, execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
export async function withStudio(
  run,
  { prepare, ready = ".editor", launch } = {},
) {
  assert.ok(
    process.env.XAUTHORITY?.includes("xvfb-run."),
    "Only run inside xvfb-run",
  );
  const folder = mkdtempSync(join(tmpdir(), "studio-ui-"));
  const original = resolve(
    process.argv[2] || "src-tauri/target/release/musedash-studio",
  );
  const binary = prepare ? prepare(original, folder) : original;
  const cli = join(resolve(original, ".."), "mdc");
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
        HOME: folder,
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
  async function send(
    path,
    data,
    method = data === undefined ? "GET" : "POST",
  ) {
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
    const args = launch ? launch(folder, cli) : [];
    const response = await send("/session", {
      capabilities: {
        alwaysMatch: { "webkitgtk:browserOptions": { binary, args } },
      },
    });
    session = "/session/" + response.sessionId;
    console.log("WebKit session", response.capabilities.browserVersion);
    await until(
      () =>
        js(
          "return !!document.querySelector(arguments[0])&&!document.querySelector('.busy')",
          ready,
        ),
      "wait for " + ready,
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
    const press = (key, ctrlKey = false) =>
      js(
        "window.dispatchEvent(new KeyboardEvent('keydown',{key:arguments[0],code:arguments[0],ctrlKey:arguments[1]}))",
        key,
        ctrlKey,
      );
    const count = async () => parseInt(await text(".count"), 10);
    // Update a controlled field through the browser's own setter. These
    // helpers keep marker times synchronized with the visible audio clock.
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
    const mark = async (index, second) => {
      const panel = "[role=tabpanel]:not([hidden])";
      const label =
        String(Math.floor(second / 60)).padStart(2, "0") +
        ":" +
        (second % 60).toFixed(3).padStart(6, "0");
      await value(panel + " input[type=number]", second);
      await click(panel + " section:first-child .actions button");
      await until(
        async () => (await text(".clock")).startsWith(label),
        "move to marker " + label,
      );
      await click(
        panel +
          " section:nth-child(2) .actions button:nth-child(" +
          index +
          ")",
      );
    };
    const openChoosers =
      "选择音视频|选择要校验的谱包|选择要打包的谱面|批量选择媒体或工程|选择批量输出目录";
    const pickerTitles = "保存 MD|保存 OGG|" + openChoosers;
    const chooseFile = async (selector, path, beforeSubmit) => {
      // The first tool menu is imported asynchronously. Do not click until
      // its action has mounted and the preceding job has released its lock.
      await until(
        () =>
          js(
            `
        const elem=document.querySelector(arguments[0]);
        return !!elem&&!elem.disabled&&!elem.closest("[inert]");
      `,
            selector,
          ),
        "file action " + selector,
      );
      await click(selector);
      const tool = (...args) =>
        execFileSync("xdotool", args, {
          encoding: "utf8",
          stdio: ["ignore", "pipe", "ignore"],
        }).trim();
      let id;
      await until(() => {
        try {
          id = tool("search", "--onlyvisible", "--name", pickerTitles)
            .split("\n")
            .pop();
          return !!id;
        } catch {
          return false;
        }
      }, "native file dialog");
      tool("windowfocus", "--sync", id);
      if (beforeSubmit) await beforeSubmit();
      if (path === null) {
        tool("key", "Escape");
        await until(() => {
          try {
            return !tool("search", "--onlyvisible", "--name", pickerTitles)
              .split("\n")
              .includes(id);
          } catch {
            return true;
          }
        }, "cancel native picker");
        return;
      }
      // On the GTK Recent page the folder accept button can stay disabled,
      // even for a valid absolute path. First enter the isolated test home.
      if (selector === '[data-action="folder"]') {
        tool("key", "--delay", "160", "alt+Home");
        await wait(200);
      }
      // GTK changes focus to a newly realized location entry on Ctrl+L.
      // Separate keydown and keyup; delaying only the first key is unreliable.
      tool("key", "--clearmodifiers", "--delay", "160", "ctrl+l");
      tool("key", "--clearmodifiers", "ctrl+a");
      tool("type", "--delay", "4", path);
      await wait(350); // allow GtkFileChooser to finish path completion
      tool("key", "Return");
      await wait(420);
      if (
        [
          "button.open",
          ".modal .wide",
          '[data-tool="import"]',
          '[data-tool="verify"]',
          '[data-action="verify-another"]',
          '[data-action="batch-add"]',
          '[data-action="folder"]',
        ].includes(selector)
      ) {
        try {
          if (
            tool("search", "--onlyvisible", "--name", openChoosers).includes(id)
          ) {
            tool("key", "Return");
          }
        } catch {}
      }
    };
    await run({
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
      key,
      count,
      chooseFile,
      value,
      mark,
    });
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
}
