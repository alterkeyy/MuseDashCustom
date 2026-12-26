// Compare an already-open large.mdc on two builds with identical display settings.
import { resolve } from "node:path";
import { withStudio } from "./webkit-driver.mjs";

if (!process.argv[3])
  throw Error("Expected a desktop executable and a synthetic large.mdc");
await withStudio(
  async ({ send, until, chooseFile, count, present, text, screenshot }) => {
    const fixture = resolve(process.argv[3]);
    await chooseFile("button.open", fixture);
    await until(
      async () => (await count()) === 10000 && !(await present(".busy")),
      "load 10k",
    );
    console.log("Loaded 3 x 10k", await text("h1"));
    const times = [],
      remove = [],
      restore = [];
    for (let batch = 0; batch <= 5; batch++) {
      const result = await send("/execute/async", {
        script: `const done = arguments[0]; (${measureBlock.toString()})().then(
        results=>done({ok:true,results}), error=>done({ok:false,reason:String(error)})
        )`,
        args: [],
      });
      if (!result.ok) throw new Error(result.reason);
      if (batch)
        for (const [a, b] of result.results) {
          remove.push(a);
          restore.push(b);
          times.push(a, b);
        }
    }
    const stats = (values) => {
      values.sort((a, b) => a - b);
      return {
        n: values.length,
        median: (values[values.length / 2 - 1] + values[values.length / 2]) / 2,
        p95: values[Math.ceil(values.length * 0.95) - 1],
        max: values.at(-1),
      };
    };
    console.log(
      "Perf",
      JSON.stringify({
        edit: stats(times),
        remove: stats(remove),
        restore: stats(restore),
      }),
    );
    await screenshot("end-perf");
  },
);

// Executed by WebKit. Keep it self-contained so Node can still parse it.
async function measureBlock() {
  const frames = () => new Promise((r) => requestAnimationFrame(r));
  const count = () =>
    parseInt(document.querySelector(".count").textContent, 10);
  const results = [];
  // Independent actions. The debounce gap is outside the measured interval.
  const pause = () => new Promise((r) => setTimeout(r, 45));
  const waitFor = async (f) => {
    const start = performance.now();
    do {
      await frames();
      if (performance.now() - start > 2000)
        throw Error(
          "response timeout: " +
            count() +
            " groups, " +
            results.length +
            " completed cycles",
        );
    } while (!f() || document.querySelector(".busy"));
  };

  for (let i = 0; i < 10; i++) {
    document.querySelector('[aria-label="下一个音符"]').click();
    await waitFor(() => document.querySelector('[aria-label="删除"]'));
    await pause();
    const start = performance.now();
    document.querySelector('[aria-label="删除"]').click();
    await waitFor(() => count() === 9999);
    const del = performance.now();
    await pause();
    const startUndo = performance.now();
    const undoButton = document.querySelector('[aria-label="撤销"]');
    if (!undoButton || undoButton.disabled)
      throw Error("undo unavailable, gestures=" + count());
    undoButton.click();
    await waitFor(() => count() === 10000);
    const undo = performance.now();
    results.push([del - start, undo - startUndo]);
    await pause();
  }

  return results;
}
