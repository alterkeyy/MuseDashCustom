import { Component, lazy, Suspense, type ComponentProps } from "react";
import { toast } from "sonner";

// Mount the entire Radix dialog together, so its initial focus is assigned
// only after the requested controls have loaded.
const Dialogs = lazy(() =>
  import("./Dialogs").then((m) => ({ default: m.Dialogs })),
);

// A failed import or render inside a tool must not unmount a working editor.
// The parent keys this boundary by the kind of the active dialog.
export class DialogHost extends Component<
  ComponentProps<typeof Dialogs>,
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    this.props.close();
    toast.error("无法打开此工具。当前工程仍在，可以先另存为 MDC。", {
      duration: 8000,
    });
  }
  render() {
    if (this.state.failed) return null;
    return (
      <Suspense
        fallback={
          <div className="shade" role="status" aria-label="正在打开工具" />
        }
      >
        <Dialogs {...this.props} />
      </Suspense>
    );
  }
}
