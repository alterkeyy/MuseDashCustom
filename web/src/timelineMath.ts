// Include enough room for minute labels and fractional seconds at high zoom.
export function rulerStep(pxPerSecond: number) {
  const candidates = [0.25, 0.5, 1, 2, 5, 10, 15, 30, 60];
  return (
    candidates.find((step) => step * pxPerSecond >= (step < 1 ? 67 : 48)) ?? 60
  );
}

// Marker positions are stored in whole milliseconds. Never round the right
// boundary past the decoded duration.
export function regionBounds(first: number, last: number, duration: number) {
  const ms = (time: number) =>
    Math.floor(Math.min(Math.max(time, 0), duration) * 1000);
  const a = ms(Math.min(first, last));
  const b = ms(Math.max(first, last));
  return { a, b, valid: b - a >= 250 };
}
