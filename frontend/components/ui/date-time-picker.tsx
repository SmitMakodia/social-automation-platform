"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { CalendarIcon, CheckIcon, ClockIcon, CloseIcon, GlobeIcon } from "@/components/icons";
import { isoDay, MonthGrid, parseIsoDay } from "@/components/ui/month-grid";
import { cn } from "@/lib/cn";
import { browserTimezone, formatIn, utcToWallClock, wallClockToUtc } from "@/lib/timezone";

const HOURS = Array.from({ length: 24 }, (_, index) => index);
const MINUTES = [0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55];

function hourLabel(hour: number): string {
  const suffix = hour < 12 ? "am" : "pm";
  const display = hour % 12 === 0 ? 12 : hour % 12;
  return `${display}${suffix}`;
}

function presetFor(kind: string, timeZone: string): string {
  const nowWall = utcToWallClock(new Date(), timeZone);
  const base = parseIsoDay(nowWall.slice(0, 10));

  if (kind === "in-an-hour") {
    const target = new Date(Date.now() + 60 * 60 * 1000);
    return utcToWallClock(target, timeZone);
  }
  if (kind === "tomorrow") base.setDate(base.getDate() + 1);
  if (kind === "next-week") base.setDate(base.getDate() + 7);
  if (kind === "monday") {
    const delta = (8 - (base.getDay() || 7)) % 7 || 7;
    base.setDate(base.getDate() + delta);
  }
  return `${isoDay(base)}T09:00`;
}

const PRESETS = [
  { key: "in-an-hour", label: "In an hour" },
  { key: "tomorrow", label: "Tomorrow 9am" },
  { key: "monday", label: "Next Monday 9am" },
  { key: "next-week", label: "In a week" },
];

export function DateTimePicker({
  value,
  onChange,
  timeZone,
  label = "Publish at",
  minimum,
}: {
  value: string;
  onChange: (next: string) => void;
  timeZone: string;
  label?: string;
  minimum?: string;
}) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const selectedDay = value ? value.slice(0, 10) : "";
  const selectedHour = value ? Number(value.slice(11, 13)) : 9;
  const selectedMinute = value ? Number(value.slice(14, 16)) : 0;

  const [month, setMonth] = useState(() =>
    selectedDay ? parseIsoDay(selectedDay) : parseIsoDay(utcToWallClock(new Date(), timeZone).slice(0, 10)),
  );

  useEffect(() => {
    function onPointerDown(event: MouseEvent) {
      if (!containerRef.current?.contains(event.target as Node)) setOpen(false);
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    if (open) {
      document.addEventListener("mousedown", onPointerDown);
      document.addEventListener("keydown", onKey);
    }
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const today = utcToWallClock(new Date(), timeZone).slice(0, 10);

  const instant = value ? wallClockToUtc(value, timeZone) : "";
  const isPast = instant ? new Date(instant).getTime() <= Date.now() : false;
  const belowMinimum = minimum && value ? value < minimum : false;

  const summary = useMemo(() => {
    if (!value) return "Pick a date and time";
    return formatIn(instant, timeZone, "EEE d MMM yyyy, HH:mm");
  }, [value, instant, timeZone]);

  function setDay(day: string) {
    const time = value ? value.slice(11, 16) : "09:00";
    onChange(`${day}T${time}`);
  }

  function setTime(hour: number, minute: number) {
    const day = selectedDay || today;
    onChange(`${day}T${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`);
  }

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((current) => !current)}
        aria-haspopup="dialog"
        aria-expanded={open}
        className={cn(
          "flex h-9 w-full items-center justify-between gap-2 rounded-[var(--radius-md)] border bg-[var(--surface-2)] px-3 text-left text-[13px] transition-colors duration-[var(--duration-fast)] hover:border-[var(--border-strong)]",
          isPast || belowMinimum
            ? "border-[var(--status-critical)]"
            : open
              ? "border-[var(--brand)]"
              : "border-[var(--border-hairline)]",
        )}
      >
        <span className="flex min-w-0 items-center gap-2">
          <CalendarIcon size={14} />
          <span className={cn("truncate", !value && "text-[var(--ink-muted)]")}>{summary}</span>
        </span>
        {value ? (
          <span
            role="button"
            tabIndex={0}
            aria-label="Clear"
            onClick={(event) => {
              event.stopPropagation();
              onChange("");
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.stopPropagation();
                onChange("");
              }
            }}
            className="grid h-5 w-5 shrink-0 place-items-center rounded-full text-[var(--ink-muted)] transition-colors hover:bg-[var(--surface-3)] hover:text-[var(--ink-primary)]"
          >
            <CloseIcon size={12} />
          </span>
        ) : null}
      </button>

      {open ? (
        <div className="absolute z-40 mt-1.5 w-[300px] origin-top animate-[fadeIn_.15s_ease-out] overflow-hidden rounded-[var(--radius-lg)] border border-[var(--border-hairline)] bg-[var(--surface-1)] shadow-[var(--shadow-3)]">
          <div className="flex flex-wrap gap-1 border-b border-[var(--border-hairline)] p-2.5">
            {PRESETS.map((preset) => (
              <button
                key={preset.key}
                type="button"
                onClick={() => onChange(presetFor(preset.key, timeZone))}
                className="rounded-[var(--radius-pill)] border border-[var(--border-hairline)] px-2 py-0.5 text-[11px] text-[var(--ink-secondary)] transition-colors duration-[var(--duration-fast)] hover:border-[var(--brand)] hover:text-[var(--brand)]"
              >
                {preset.label}
              </button>
            ))}
          </div>

          <div className="p-2.5">
            <MonthGrid
              month={month}
              onMonthChange={setMonth}
              selected={selectedDay}
              today={today}
              onSelect={setDay}
              compact
            />
          </div>

          <div className="space-y-2 border-t border-[var(--border-hairline)] p-2.5">
            <div className="flex items-center gap-1.5 text-[11px] font-medium text-[var(--ink-secondary)]">
              <ClockIcon size={12} />
              Time
              <span className="tabular ml-auto font-semibold text-[var(--ink-primary)]">
                {String(selectedHour).padStart(2, "0")}:{String(selectedMinute).padStart(2, "0")}
              </span>
            </div>

            <div className="scroll-x flex gap-1 pb-1">
              {HOURS.map((hour) => (
                <button
                  key={hour}
                  type="button"
                  onClick={() => setTime(hour, selectedMinute)}
                  className={cn(
                    "tabular shrink-0 rounded-[var(--radius-md)] px-2 py-1 text-[11px] transition-colors duration-[var(--duration-fast)]",
                    hour === selectedHour
                      ? "bg-[var(--brand)] font-medium text-[var(--brand-contrast)]"
                      : "text-[var(--ink-secondary)] hover:bg-[var(--surface-3)]",
                  )}
                >
                  {hourLabel(hour)}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap gap-1">
              {MINUTES.map((minute) => (
                <button
                  key={minute}
                  type="button"
                  onClick={() => setTime(selectedHour, minute)}
                  className={cn(
                    "tabular w-9 rounded-[var(--radius-md)] py-1 text-[11px] transition-colors duration-[var(--duration-fast)]",
                    minute === selectedMinute
                      ? "bg-[var(--brand-soft)] font-medium text-[var(--brand-ink)]"
                      : "text-[var(--ink-secondary)] hover:bg-[var(--surface-3)]",
                  )}
                >
                  :{String(minute).padStart(2, "0")}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-1 border-t border-[var(--border-hairline)] bg-[var(--surface-2)] p-2.5 text-[11px]">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-[var(--ink-muted)]">
                <GlobeIcon size={11} />
                {timeZone}
              </span>
              <span className="tabular font-medium">{value ? summary : "—"}</span>
            </div>
            {browserTimezone() !== timeZone && value ? (
              <div className="flex items-center justify-between gap-2">
                <span className="text-[var(--ink-muted)]">Your device</span>
                <span className="tabular text-[var(--ink-secondary)]">
                  {formatIn(instant, browserTimezone(), "EEE d MMM, HH:mm")}
                </span>
              </div>
            ) : null}
            {isPast ? (
              <p className="text-[var(--status-critical)]">
                That moment has already passed in {timeZone}.
              </p>
            ) : null}
          </div>

          <div className="flex justify-end gap-1.5 border-t border-[var(--border-hairline)] p-2">
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="inline-flex items-center gap-1.5 rounded-[var(--radius-md)] bg-[var(--brand)] px-2.5 py-1.5 text-[11px] font-medium text-[var(--brand-contrast)] transition-colors hover:bg-[var(--brand-hover)]"
            >
              <CheckIcon size={12} />
              Done
            </button>
          </div>
        </div>
      ) : null}

      <label className="sr-only">{label}</label>
    </div>
  );
}
