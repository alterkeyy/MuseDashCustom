export type MixReport = {
  input: {
    start: number;
    duration: number;
    peak_at: number;
    integrated_lufs: number;
    true_peak_dbtp: number;
    range_lu: number | null;
    peaks: number[];
  };
  choices: {
    target_lufs: number;
    gain_db: number;
    estimated_lufs: number;
    estimated_peak_dbtp: number;
    limited_by: "gain" | "peak" | null;
  }[];
  ceiling: number;
};

// The comparison must audition the same source interval, including when the
// maximum is at an edge. This offset is relative to the current export trim.
export function peakExcerpt(
  input: Pick<MixReport["input"], "start" | "duration" | "peak_at">,
) {
  const length = Math.min(input.duration, 8);
  const offset = Math.min(
    input.duration - length,
    Math.max(0, input.peak_at - input.start - length / 2),
  );
  return { offset, length };
}

// Preserve transients even when 20 minutes are displayed in a narrow panel.
export function peakColumns(peaks: number[]) {
  const count = Math.min(144, peaks.length);
  return Array.from({ length: count }, (_, i) =>
    Math.max(
      ...peaks.slice(
        Math.floor((i * peaks.length) / count),
        Math.floor(((i + 1) * peaks.length) / count),
      ),
    ),
  );
}
