import * as Tooltip from "@radix-ui/react-tooltip";
import type { ComponentPropsWithoutRef } from "react";

type Props = ComponentPropsWithoutRef<"button"> & {
  "aria-label": string;
  hint?: string;
  shortcut?: string;
};

// Keep the actual button as the focus target. Radix handles collision-aware
// placement, focus and pointer dismissal in both WebKit and WebView2.
export function HintButton({ hint, shortcut, ...props }: Props) {
  return (
    <Tooltip.Root>
      <Tooltip.Trigger asChild>
        <button type="button" {...props} />
      </Tooltip.Trigger>
      <Tooltip.Portal>
        <Tooltip.Content
          className="hint"
          sideOffset={7}
          collisionPadding={10}
          side="top"
        >
          {hint ?? props["aria-label"]}
          {shortcut && <kbd>{shortcut}</kbd>}
          <Tooltip.Arrow className="hint-arrow" width={12} height={6} />
        </Tooltip.Content>
      </Tooltip.Portal>
    </Tooltip.Root>
  );
}
