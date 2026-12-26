// Real video and separate audio PTS, independent of personal media and devices.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    folder,
    cli,
    send,
    js,
    text,
    click,
    chooseFile,
    present,
    until,
    value,
    screenshot,
  }) => {
    const movie = join(folder, "Delayed.mov");
    const silent = join(folder, "No soundtrack.mp4");
    const ffmpeg = (...args) =>
      execFileSync("ffmpeg", ["-v", "error", "-nostdin", ...args]);
    ffmpeg(
      "-f",
      "lavfi",
      "-i",
      "color=black:s=64x64:r=5:d=12",
      "-f",
      "lavfi",
      "-i",
      "anullsrc=r=44100:cl=stereo:d=12",
      "-itsoffset",
      "2.5",
      "-f",
      "lavfi",
      "-i",
      "sine=frequency=440:duration=5:sample_rate=44100",
      "-map",
      "0:v",
      "-map",
      "1:a",
      "-map",
      "2:a",
      "-c:v",
      "mpeg4",
      "-c:a",
      "pcm_s16le",
      "-metadata",
      "title=Track test",
      "-metadata:s:a:1",
      "language=zho",
      movie,
    );
    ffmpeg("-i", movie, "-an", "-c:v", "copy", silent);
    const advanced = '[data-tool="import"]',
      submit = '[data-action="import"]',
      track = '[aria-label="导入音轨"]',
      start = ".import-fields input[max='999999999999']",
      length = ".import-fields input[max='1200']",
      bpm = ".import-fields input[max='300']";
    async function inspect(file) {
      await click(".commandbar .text");
      await chooseFile(advanced, file);
      await until(() => present(submit), "show media options");
    }
    const listen = async (duration) => {
      await click('.input-listen [data-side="after"]');
      await until(
        () =>
          js(
            `
        const a=document.querySelector(".input-listen audio");
        return !!a&&!a.paused&&a.currentTime>0.08&&Math.abs(a.duration-arguments[0])<0.04;
      `,
            duration,
          ),
        "play source preview " + duration,
      );
    };
    const reset = async () =>
      assert.ok(
        await js(
          'return !document.querySelector(".input-listen audio")?.hasAttribute("src")',
        ),
      );
    await inspect(silent);
    assert.ok(!(await present(".input-listen")));
    assert.match(await text(".option-error"), /没有音轨/);
    assert.ok(await present(submit + ":disabled"));
    await click(".modal footer button");
    await until(async () => !(await present(".modal")), "leave silent video");
    assert.equal(await text("h1"), "Orbit");
    await inspect(movie);
    assert.match(await text(".file-info"), /音轨约 00:12/);
    await listen(8);
    await value(track, 2);
    await reset();
    assert.match(await text(".file-info"), /音轨约 00:05/);
    assert.match(await text(".clip-hint"), /00:02\.500.+00:07\.500/);
    await value('[aria-label="分析音源"]', "drums");
    await listen(5);
    await value('[aria-label="分析音源"]', "mix");
    await value(start, 6);
    await reset();
    assert.match(await text(".clip-hint"), /不足 3 秒/);
    await value(start, 1);
    await value(length, 3);
    await value(bpm, 120);
    assert.match(await text(".clip-hint"), /00:02\.500.+00:05\.500/);
    await value(bpm, 15);
    assert.ok(await present(submit + ":disabled"));
    await listen(3);
    await value(bpm, 120);
    await screenshot("video");
    await send("/window/rect", { x: 0, y: 0, width: 780, height: 560 });
    assert.ok(
      await js(`
 const panel=document.querySelector(".import-fields");
 return panel.clientWidth+1>=panel.scrollWidth&&document.querySelector(".modal footer").getBoundingClientRect().bottom<=innerHeight`),
    );
    await click(submit);
    await until(
      async () =>
        !(await present(".modal,.busy")) && (await text("h1")) === "Track test",
      "read delayed track",
    );
    assert.ok(!(await present(".input-listen")));
    const output = join(folder, "selection.mdc");
    await chooseFile('.commandbar [aria-label="保存工程"]', output);
    await until(() => existsSync(output), "project written");
    const report = JSON.parse(execFileSync(cli, ["check", output, "--json"]));
    assert.ok(Math.abs(report.duration_seconds - 3) < 0.01);
    console.log(
      "Video without audio, two track timelines, bounded audition, small viewport and file seek OK",
    );
  },
);
