// Only the built-in fixture and temporary files are used. No model is launched.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { copyFileSync, existsSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

await withStudio(
  async ({
    folder,
    cli,
    js,
    text,
    click,
    chooseFile,
    until,
    present,
    screenshot,
    count,
  }) => {
    const demo = join(folder, "base.mdc");
    const orbit = join(folder, "orbit.ogg");
    const movie = join(folder, "Two audio tracks.mkv");
    const exported = join(folder, "second.mdm");
    execFileSync(cli, ["demo", "-o", demo]);
    execFileSync("python3", [
      "-c",
      "import pathlib,sys,zipfile;pathlib.Path(sys.argv[2]).write_bytes(zipfile.ZipFile(sys.argv[1]).read('music.ogg'))",
      demo,
      orbit,
    ]);
    execFileSync("ffmpeg", [
      "-nostdin",
      "-v",
      "error",
      "-f",
      "lavfi",
      "-i",
      "anullsrc=r=44100:cl=stereo",
      "-i",
      orbit,
      "-map",
      "0:a",
      "-map",
      "1:a",
      "-t",
      "12",
      "-c:a",
      "flac",
      "-metadata",
      "artist=Studio",
      "-metadata:s:a:0",
      "title=Silent",
      "-metadata:s:a:1",
      "title=Orbit Two",
      "-metadata:s:a:1",
      "language=zho",
      movie,
    ]);
    const edit = (selector, value) =>
      js(
        `
 const el=document.querySelector(arguments[0]);
 if(el.tagName==="SELECT"){
 el.value=arguments[1];
 el.dispatchEvent(new Event("change",{bubbles:true}));
 }else{
 Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call(el,arguments[1]);
 el.dispatchEvent(new Event("input",{bubbles:true}));
 }`,
        selector,
        String(value),
      );
    const panel = ".modal[data-panel=import]:not([inert])";
    const send = "[data-action=import]";
    const track = "[aria-label=导入音轨]";
    const stem = "[aria-label=分析音源]";
    const device = "[aria-label=分轨设备]";
    const start = ".import-fields input[max='999999999999']";
    const length = ".import-fields input[max='1200']";
    const bpm = ".import-fields input[max='300']";
    const previous = await count();
    await chooseFile("button.open", movie);
    await until(
      () => present(panel + " .import-problem"),
      "recovery from bad default track",
    );
    assert.match(await text(".import-problem"), /静音/);
    assert.match(await text(".file-info"), /00:12.+2 条音轨/);
    assert.equal(await text("h1"), "Orbit");
    assert.equal(await count(), previous);
    assert.ok(!(await present(".commandbar .dot")));
    assert.match(
      await js(
        "return document.querySelector(arguments[0]).options[1].text",
        track,
      ),
      /Orbit Two.*zho.*FLAC.*声道/,
    );
    await edit(start, 2);
    await edit(length, 2);
    await until(() => present(send + ":disabled"), "short clip invalid");
    await edit(length, 6);
    await edit(bpm, 30);
    await until(
      async () => (await text(".option-error")).includes("BPM"),
      "invalid manual BPM",
    );
    assert.ok(await present(send + ":disabled"));
    await edit(stem, "drums");
    await until(() => present(device), "explicit separation options");
    await edit(device, "cpu");
    assert.ok(!(await present(bpm)));
    await edit(stem, "mix");
    await until(() => present(bpm), "back to offline mix");
    await edit(bpm, 125);
    await until(() => present(send + ":enabled"), "valid retry");
    await click(send);
    await until(
      async () =>
        (await present(panel)) &&
        (await text(".import-problem")).includes("音频为静音"),
      "manual retry retains settings",
    );
    const read = (selector) =>
      js("return document.querySelector(arguments[0]).valueAsNumber", selector);
    assert.equal(await read(start), 2);
    assert.equal(await read(length), 6);
    assert.equal(await read(bpm), 125);
    assert.equal(await text("h1"), "Orbit");
    await edit(track, 2);
    assert.match(await text(".clip-hint"), /00:02.000.+00:08.000/);
    await screenshot("import-retry");
    await click(send);
    await until(
      async () =>
        !(await present(".modal,.busy")) && (await text("h1")) === "Orbit Two",
      "reopen using selected track",
    );
    assert.ok((await count()) > 0);
    await click(".commandbar .primary");
    await until(() => present(".report"), "preflight after retry");
    await chooseFile(".modal footer .primary", exported);
    await until(() => existsSync(exported), "export recovered clip");
    const report = JSON.parse(
      execFileSync(cli, ["check", exported, "--deep", "--json"]),
    );
    assert.ok(Math.abs(report.duration_seconds - 6) < 0.05);
    assert.equal(report.title, "Orbit Two");
    console.log(
      "Failed quick import, validation, manual retry, switching tracks and deep export OK",
    );

    // Only the copy in our isolated home sees this unavailable tool.
    writeFileSync(join(folder, "ffprobe"), "unavailable", {
      flag: "wx",
      mode: 0o600,
    });
    await until(
      async () => !(await present(".modal,.busy")),
      "export dismissed",
    );
    await click(".commandbar .text");
    const advanced = '[data-tool="import"]';
    await until(() => present(advanced), "advanced import");
    await chooseFile(advanced, movie);
    await until(
      () => present(panel + " .import-fields"),
      "options without ffprobe",
    );
    assert.ok(!(await present(".import-problem")));
    assert.match(await text(".import-fields"), /ffprobe/);
    const number = ".import-fields input[max='65535']";
    await edit(number, 2);
    await edit(bpm, 110);
    await click(send);
    await until(
      async () =>
        !(await present(".modal,.busy")) &&
        (await text("h1")) === "Two audio tracks",
      "manual track fallback",
    );
    assert.ok((await count()) > 0);
    console.log(
      "Advanced import without ffprobe using a manual stream number OK",
    );
  },
  {
    prepare(original, folder) {
      const copy = join(folder, "studio");
      copyFileSync(original, copy);
      return copy;
    },
  },
);
