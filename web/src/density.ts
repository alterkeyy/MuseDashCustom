// Keep the strongest bin when a long song has more two-second intervals than
// pixels can represent comfortably. Preserve leading and trailing rests.
export function densityColumns(
  bins: number[],
  seconds: number,
  step: number,
  maxBars = 80,
) {
  const count = Math.max(bins.length, Math.ceil(seconds / step));
  const group = Math.max(1, Math.ceil(count / maxBars));
  const result: { from: number; to: number; height: number }[] = [];
  for (let i = 0; i < count; i += group) {
    const from = i * step;
    if (from >= seconds) break;
    const to = Math.min(seconds, (i + group) * step);
    let height = 0;
    for (let j = i; j < Math.min(i + group, bins.length); j++)
      height = Math.max(height, bins[j]);
    result.push({ from, to, height });
  }
  return result;
}
