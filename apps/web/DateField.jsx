import React from "react";
import { CalendarDays } from "lucide-react";

export function DateField({
  value,
  min,
  max,
  disabled = false,
  onChange,
  ariaLabel,
  placeholder = "选择日期",
}) {
  return (
    <span className={"date-control" + (disabled ? " disabled" : "")}>
      <span className="date-value" aria-hidden="true">
        {value ? value.replace(/-/g, "/") : placeholder}
      </span>
      <CalendarDays size={18} aria-hidden="true" />
      <input
        type="date"
        value={value || ""}
        min={min || undefined}
        max={max || undefined}
        disabled={disabled}
        aria-label={ariaLabel}
        onChange={(event) => onChange(event.target.value)}
        onClick={(event) => {
          if (typeof event.currentTarget.showPicker === "function") {
            try {
              event.currentTarget.showPicker();
            } catch {}
          }
        }}
      />
    </span>
  );
}
