// Linux only. Use generated fixtures and WebKitGTK on an isolated display.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { basename, resolve } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
import { withStudio } from "./webkit-driver.mjs";

const [binary, path, times = "20", seconds = "60"] = process.argv.slice(2);
const rounds = Number(times),
  duration = Number(seconds);
assert.ok(
  binary && path && existsSync(path),
  "Pass the binary and a generated 180.mdc or 180.wav",
);
assert.ok(Number.isInteger(rounds) && rounds > 0 && rounds <= 100);
assert.ok(Number.isInteger(duration) && duration >= 0 && duration <= 120);
const fixture = resolve(path);

function memory(root) {
  const ids = new Set([root]);
  let rss = 0,
    main = 0,
    descriptors = 0,
    total = 0;
  for (const pid of ids) {
    const dir = "/proc/" + pid;
    try {
      const status = readFileSync(dir + "/status", "utf8");
      const resident = Number(status.match(/^VmRSS:\s+(\d+)/m)?.[1] ?? 0);
      const count = readdirSync(dir + "/fd").length;
      if (pid === root) {
        main = resident;
        descriptors = count;
      }
      total += count;
      rss += resident;
      for (const thread of readdirSync(dir + "/task")) {
        try {
          const children = readFileSync(
            dir + "/task/" + thread + "/children",
            "utf8",
          );
          for (const child of children.split(/\s+/)) {
            if (child) ids.add(Number(child));
          }
        } catch (error) {
          if (error.code !== "ENOENT") throw error;
        }
      }
    } catch (error) {
      if (error.code !== "ENOENT" || pid === root) throw error;
    }
  }
  return {
    mainMiB: Math.round(main / 1024),
    treeMiB: Math.round(rss / 1024),
    mainFd: descriptors,
    treeFd: total,
    processes: ids.size,
  };
}

function monitor() {
  // Only observe load events and the first fully unlocked animation frame.
  // The instrumented page is a private copy of the packaged desktop.
  const original = HTMLMediaElement.prototype.load;
  HTMLMediaElement.prototype.load = function () {
    if (this.getAttribute("src")) {
      this.addEventListener(
        "canplay",
        () => {
          const row = window.probe;
          if (row.started !== undefined)
            row.canPlay = performance.now() - row.started;
        },
        { once: true },
      );
      window.probe.audio = this;
    }
    return original.call(this);
  };
  const observer = new MutationObserver(() => {
    const row = window.probe;
    if (!row) return;
    if (document.querySelector(".busy") && row.started === undefined) {
      row.started = performance.now();
    }
    if (
      row.started !== undefined &&
      !document.querySelector(".busy") &&
      !row.scheduled
    ) {
      row.scheduled = true;
      requestAnimationFrame(() => {
        if (document.querySelector(".editor"))
          row.ready = performance.now() - row.started;
      });
    }
  });
  observer.observe(document.body, { childList: true, subtree: true });
}

function playback(seconds) {
  const dt = [];
  const audio = window.probe.audio;
  let first, last;
  const initial = audio.currentTime;
  function frame() {
    const now = performance.now();
    if (first === undefined) first = now;
    else dt.push(now - last);
    last = now;
    if (now - first < seconds * 1000) requestAnimationFrame(frame);
    else {
      dt.sort((a, b) => a - b);
      const percentile = (n) => dt[Math.ceil(dt.length * n) - 1];
      window.framesReport = {
        samples: dt.length,
        median: percentile(0.5),
        p95: percentile(0.95),
        max: dt.at(-1),
        over33: dt.filter((t) => t > 33.4).length,
        elapsed: (now - first) / 1000,
        musicSeconds: audio.currentTime - initial,
      };
    }
  }
  requestAnimationFrame(frame);
}

await withStudio(async ({ js, until, click, text, chooseFile }) => {
  const tool = (...args) =>
    execFileSync("xdotool", args, { encoding: "utf8" }).trim();
  const id = tool("search", "--onlyvisible", "--name", "MuseDashCustom Studio")
    .split("\n")
    .pop();
  const pid = Number(tool("getwindowpid", id));
  assert.ok(Number.isInteger(pid) && pid > 0);
  await js("(" + monitor.toString() + ")()");
  const rows = [];
  for (let i = 0; i <= rounds; i++) {
    await js("window.probe={}");
    await chooseFile("button.open", fixture);
    await until(
      () => js("return !!(window.probe.ready && window.probe.canPlay)"),
      "editor unlocked and audio can play",
    );
    assert.equal(await text(".filename"), basename(fixture));
    await wait(250);
    const reading = await js(
      "return {ready:window.probe.ready,canPlay:window.probe.canPlay}",
    );
    const row = { round: i, ...reading, ...memory(pid) };
    if (i) rows.push(row);
    console.log(JSON.stringify(row));
  }
  const median = (name) => {
    const v = rows.map((row) => row[name]).sort((a, b) => a - b);
    return (
      (v[Math.floor(v.length / 2)] + v[Math.floor((v.length - 1) / 2)]) / 2
    );
  };
  console.log(
    JSON.stringify({
      round: "median",
      ready: median("ready"),
      canPlay: median("canPlay"),
      treeMiB: median("treeMiB"),
      mainMiB: median("mainMiB"),
      treeFd: median("treeFd"),
    }),
  );
  if (duration) {
    await click(".play");
    await until(() => js("return window.probe.audio.currentTime>0.3"), "play");
    await js("(" + playback.toString() + ")(arguments[0])", duration);
    // No WebDriver queries or in-page timers during the measurement.
    await wait(duration * 1000);
    await until(() => js("return !!window.framesReport"), "animation samples");
    const frames = await js("return window.framesReport");
    await click(".play");
    console.log(JSON.stringify({ playback: frames }));
    assert.ok(
      Math.abs(frames.elapsed - frames.musicSeconds) < 1.5,
      "playback stalled",
    );
  }
});
