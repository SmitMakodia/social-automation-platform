"use client";

import { useMemo, useState } from "react";

import { ChevronLeftIcon, ChevronRightIcon } from "@/components/icons";
import { cn } from "@/lib/cn";

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

export function isoDay(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(
    date.getDate(),
  ).padStart(2, "0")}`;
}

export function parseIsoDay(value: string): Date {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(year ?? 1970, (month ?? 1) - 1, day ?? 1);
}

function gridStart(month: Date): Date {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const offset = (first.getDay() - 1 + 7) % 7;
  return new Date(first.getFullYear(), first.getMonth(), first.getDate() - offset);
}

export function MonthGrid({
  month,
  onMonthChange,
  selected,
  today,
  counts,
  onSelect,
  renderDay,
  compact = false,
}: {
  month: Date;
  onMonthChange: (next: Date) => void;
  selected?: string | null;
  today?: string;
  counts?: Map<string, number>;
  onSelect?: (day: string) => void;
  renderDay?: (day: string, inMonth: boolean) => React.ReactNode;
  compact?: boolean;
}) {
  const [jumping, setJumping] = useState(false);
  const years = useMemo(() => {
    const current = new Date().getFullYear();
    return Array.from({ length: 11 }, (_, index) => current - 3 + index);
  }, []);

  const start = gridStart(month);
  const days = Array.from({ length: 42 }, (_, index) => {
    const date = new Date(start);
    date.setDate(start.getDate() + index);
    return date;
  });

  function shift(delta: number) {
    onMonthChange(new Date(month.getFullYear(), month.getMonth() + delta, 1));
  }

  return (
    <div className="select-none">
      <div className="flex items-center justify-between gap-1 px-1 pb-2">
        <button
          type="button"
          aria-label="Previous month"
          onClick={() => shift(-1)}
          className="grid h-7 w-7 place-items-center rounded-[var(--radius-md)] text-[var(--ink-secondary)] transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]"
        >
          <ChevronLeftIcon size={14} />
        </button>

        <button
          type="button"
          onClick={() => setJumping((value) => !value)}
          aria-expanded={jumping}
          className="rounded-[var(--radius-md)] px-2.5 py-1 text-[13px] font-semibold transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)]"
        >
          {MONTHS[month.getMonth()]} {month.getFullYear()}
        </button>

        <button
          type="button"
          aria-label="Next month"
          onClick={() => shift(1)}
          className="grid h-7 w-7 place-items-center rounded-[var(--radius-md)] text-[var(--ink-secondary)] transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]"
        >
          <ChevronRightIcon size={14} />
        </button>
      </div>

      {jumping ? (
        <div className="animate-[fadeIn_.15s_ease-out] space-y-2 px-1 pb-2">
          <div className="grid grid-cols-3 gap-1">
            {MONTHS.map((name, index) => (
              <button
                key={name}
                type="button"
                onClick={() => onMonthChange(new Date(month.getFullYear(), index, 1))}
                className={cn(
                  "rounded-[var(--radius-md)] px-1 py-1.5 text-[11px] transition-colors duration-[var(--duration-fast)]",
                  index === month.getMonth()
                    ? "bg-[var(--brand)] font-medium text-[var(--brand-contrast)]"
                    : "text-[var(--ink-secondary)] hover:bg-[var(--surface-3)]",
                )}
              >
                {name.slice(0, 3)}
              </button>
            ))}
          </div>
          <div className="scroll-x flex gap-1 border-t border-[var(--border-hairline)] pt-2">
            {years.map((year) => (
              <button
                key={year}
                type="button"
                onClick={() => {
                  onMonthChange(new Date(year, month.getMonth(), 1));
                  setJumping(false);
                }}
                className={cn(
                  "tabular shrink-0 rounded-[var(--radius-md)] px-2 py-1 text-[11px] transition-colors duration-[var(--duration-fast)]",
                  year === month.getFullYear()
                    ? "bg-[var(--brand-soft)] font-medium text-[var(--brand-ink)]"
                    : "text-[var(--ink-secondary)] hover:bg-[var(--surface-3)]",
                )}
              >
                {year}
              </button>
            ))}
          </div>
        </div>
      ) : null}

      <div className="grid grid-cols-7 gap-px">
        {DAY_NAMES.map((name) => (
          <div
            key={name}
            className="pb-1 text-center text-[10px] font-medium text-[var(--ink-muted)]"
          >
            {compact ? name.slice(0, 1) : name}
          </div>
        ))}

        {days.map((date) => {
          const key = isoDay(date);
          const inMonth = date.getMonth() === month.getMonth();
          const isToday = key === today;
          const isSelected = key === selected;
          const count = counts?.get(key) ?? 0;

          if (renderDay) {
            return (
              <div key={key} className="contents">
                {renderDay(key, inMonth)}
              </div>
            );
          }

          return (
            <button
              key={key}
              type="button"
              onClick={() => onSelect?.(key)}
              aria-current={isToday ? "date" : undefined}
              aria-pressed={isSelected}
              className={cn(
                "relative grid place-items-center rounded-[var(--radius-md)] text-[12px] transition-all duration-[var(--duration-fast)] ease-[var(--ease-out)] hover:bg-[var(--surface-3)]",
                compact ? "h-8" : "h-9",
                !inMonth && "text-[var(--ink-muted)] opacity-45",
                isSelected &&
                  "bg-[var(--brand)] font-semibold text-[var(--brand-contrast)] hover:bg-[var(--brand-hover)]",
                !isSelected && isToday && "font-semibold text-[var(--brand)]",
              )}
            >
              <span className="tabular">{date.getDate()}</span>
              {count > 0 && !isSelected ? (
                <span
                  aria-hidden
                  className="absolute bottom-1 h-1 w-1 rounded-full bg-[var(--brand)]"
                />
              ) : null}
            </button>
          );
        })}
      </div>
    </div>
  );
}
