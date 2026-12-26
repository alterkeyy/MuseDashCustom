import type { Options, TrackInfo } from "./model";

// Only reject impossible user-provided options. A container's reported
// duration can be approximate or missing; the decoder is authoritative.
export function importPlan(
  options: Options,
  reported?: number | null,
  stream?: TrackInfo,
) {
  const { start, length, manual_bpm: bpm, track, stem } = options;
  let error = "";
  if (!Number.isInteger(track) || track < 1 || track > 65535)
    error = "音轨编号从 1 开始。";
  else if (!Number.isFinite(start) || start < 0 || start >= 1e12)
    error = "请填写有效的开始时间。";
  else if (length !== 0 && !(length >= 3 && length <= 1200))
    error = "长度应为 3 至 1,200 秒，或填 0 到曲末。";
  const canListen = !error;
  if (canListen && bpm !== 0 && !(bpm >= 40 && bpm <= 300))
    error = "手动速度应为 40 至 300 BPM，或填 0 自动分析。";
  else if (canListen && bpm !== 0 && stem !== "mix")
    error = "使用分轨时请关闭手动铺拍。";
  const first = stream?.start ?? 0;
  const begin = Math.max(start, first);
  const end = stream?.duration ? first + stream.duration : reported;
  const left =
    end && Number.isFinite(end) && end > 0
      ? Math.max(0, end - begin)
      : undefined;
  const clip =
    left === undefined ? length || null : Math.min(length || left, left);
  const tooLong = clip !== null && clip > 1200.01;
  const tooShort = clip !== null && clip < 2.99;
  return { error, begin, clip, tooLong, tooShort, canListen };
}
