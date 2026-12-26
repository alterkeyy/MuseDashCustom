import { useState } from "react";
import { bound } from "./model";

export function Numeric({
  name,
  value,
  min,
  max,
  onChange,
  step = 1,
  strict = false,
}: {
  name: string;
  value: number;
  min: number;
  max: number;
  onChange: (n: number) => void;
  step?: number;
  strict?: boolean;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const normalize = (v: number) =>
    bound(step === 1 ? Math.round(v) : Math.round(v * 1000) / 1000, min, max);
  return (
    <label>
      {name}
      <input
        type="number"
        min={min}
        max={max}
        step={step}
        required={strict}
        value={draft ?? (Number.isFinite(value) ? value : "")}
        onChange={(e) => {
          setDraft(e.target.value);
          if (strict) onChange(e.target.valueAsNumber);
          else if (Number.isFinite(e.target.valueAsNumber))
            onChange(normalize(e.target.valueAsNumber));
        }}
        onBlur={(e) => {
          if (!strict && Number.isFinite(e.target.valueAsNumber))
            onChange(normalize(e.target.valueAsNumber));
          setDraft(null);
        }}
      />
    </label>
  );
}
