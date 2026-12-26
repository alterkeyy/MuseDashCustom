import { FileMusic, ListMusic, PackagePlus } from "lucide-react";
import { basename } from "./model";

export type DropAction =
  | { kind: "open"; path: string }
  | { kind: "pack"; files: string[] }
  | { kind: "batchSetup"; files: string[] };

export function routeDrop(paths: string[]): DropAction | null {
  const files = [...new Set(paths)];
  if (files.length === 0) return null;
  if (files.length === 1) return { kind: "open", path: files[0] };
  return files.every((path) => /\.mdm$/i.test(path))
    ? { kind: "pack", files }
    : { kind: "batchSetup", files };
}

export function DropOverlay({
  action,
  dirty,
}: {
  action: DropAction;
  dirty: boolean;
}) {
  const icon =
    action.kind === "open" ? (
      <FileMusic />
    ) : action.kind === "pack" ? (
      <PackagePlus />
    ) : (
      <ListMusic />
    );
  const title =
    action.kind === "open"
      ? "松开以打开文件"
      : action.kind === "pack"
        ? "松开以创建多曲包"
        : "松开以批量制谱";
  const detail =
    action.kind === "open"
      ? basename(action.path)
      : action.files.length + " 份文件 · " + basename(action.files[0]) + " 等";
  return (
    <div className="drop" role="status" data-drop={action.kind}>
      {icon}
      <strong>{title}</strong>
      <span>{detail}</span>
      <small>
        {action.kind === "open"
          ? dirty
            ? "打开前会提示保存当前修改"
            : "仅在本机读取"
          : "先检查清单，再选择输出位置"}
      </small>
    </div>
  );
}
