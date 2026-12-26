export type Practice = {
  a: number;
  b: number;
  level: number;
  speed: number;
  repeats: number;
  gapMs: number;
};
export type PracticeReport = {
  title: string;
  level: number;
  speed: number;
  repeats: number;
  bpm: number;
  last_bar: number;
  groups: number;
  per_repeat: number;
  omitted_ranges: number;
  lead_seconds: number;
  clip_seconds: number;
  rest_seconds: number;
  duration_seconds: number;
};
export type PracticeActions = {
  supplemented?: boolean;
  back?: () => void;
  initial: Practice;
  inspect: (spec: Practice) => Promise<PracticeReport | string | undefined>;
  listen: (spec: Practice) => Promise<ArrayBuffer | undefined>;
  write: (spec: Practice, title: string) => void;
};
export function practiceIssue({ speed, repeats, gapMs }: Practice) {
  if (!Number.isInteger(speed) || speed < 50 || speed > 125)
    return "速度应为 50% 至 125% 的整数。";
  if (!Number.isInteger(repeats) || repeats < 1 || repeats > 12)
    return "练习轮数应为 1 到 12 的整数。";
  if (!Number.isInteger(gapMs) || gapMs < 250 || gapMs > 5000)
    return "每轮休息时间应为 250 到 5,000 毫秒的整数。";
  return "";
}
