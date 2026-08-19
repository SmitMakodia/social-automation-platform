"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import {
  CalendarIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ClockIcon,
  ComposeIcon,
  PlatformIcon,
} from "@/components/icons";
import { Alert, Badge, Button, Card, SegmentedControl, Tooltip } from "@/components/ui";
import { Drawer } from "@/components/ui/drawer";
import { apiFetch, ApiClientError } from "@/lib/api-client";
import { dateTime } from "@/lib/format";
import { TimezoneNotice } from "@/components/ui/timezone-select";
import { dayKeyIn, formatIn, nowIn, utcToWallClock, wallClockToUtc } from "@/lib/timezone";
import { platformColor, platformLabel, STATUS_LABEL, STATUS_TONE } from "@/lib/platforms";

type Item = {
  post_id: string;
  target_id: string;
  title: string;
  platform: string;
  color_slot: number;
  status: string;
  post_status: string;
  scheduled_at: string;
  published_at: string | null;
  permalink: string | null;
};

const WEEK_START = 1;
const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTH_NAMES = [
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
const YEARS = Array.from({ length: 11 }, (_, index) => new Date().getFullYear() - 3 + index);

function startOfMonthGrid(month: Date): Date {
  const first = new Date(month.getFullYear(), month.getMonth(), 1);
  const offset = (first.getDay() - WEEK_START + 7) % 7;
  return new Date(first.getFullYear(), first.getMonth(), first.getDate() - offset);
}

function isoDay(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
}

export function CalendarBoard({
  items,
  workspace,
}: {
  items: Item[];
  workspace: { timezone: string };
}) {
  const router = useRouter();
  const zone = workspace.timezone;
  const [cursor, setCursor] = useState(() => nowIn(workspace.timezone));
  const [view, setView] = useState<"month" | "list">("month");
  const [dragging, setDragging] = useState<Item | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [jumping, setJumping] = useState(false);
  const [openDay, setOpenDay] = useState<string | null>(null);

  const reschedule = useMutation({
    mutationFn: ({ targetId, when }: { targetId: string; when: string }) =>
      apiFetch(`/posts/targets/${targetId}/reschedule`, {
        method: "POST",
        body: { scheduled_at: when },
      }),
    onSuccess: () => {
      setError(null);
      router.refresh();
    },
    onError: (exception) =>
      setError(
        exception instanceof ApiClientError ? exception.message : "Could not move that item",
      ),
  });

  const byDay = useMemo(() => {
    const map = new Map<string, Item[]>();
    for (const item of items) {
      const key = dayKeyIn(item.scheduled_at, zone);
      const list = map.get(key) ?? [];
      list.push(item);
      map.set(key, list);
    }
    for (const list of map.values()) {
      list.sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at));
    }
    return map;
  }, [items, zone]);

  const gridStart = startOfMonthGrid(cursor);
  const days = Array.from({ length: 42 }, (_, index) => {
    const date = new Date(gridStart);
    date.setDate(gridStart.getDate() + index);
    return date;
  });

  const monthLabel = new Intl.DateTimeFormat("en", {
    month: "long",
    year: "numeric",
  }).format(cursor);

  function shiftMonth(delta: number) {
    setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + delta, 1));
  }

  function onDrop(date: Date) {
    if (!dragging) return;
    if (dragging.status !== "scheduled") {
      setError("Only a scheduled item can be moved.");
      setDragging(null);
      return;
    }
    const clockTime = utcToWallClock(dragging.scheduled_at, zone).slice(11, 16);
    const targetWallClock = `${isoDay(date)}T${clockTime}`;
    const instant = wallClockToUtc(targetWallClock, zone);

    if (new Date(instant).getTime() <= Date.now()) {
      setError(`Pick a time in the future. ${targetWallClock.replace("T", " ")} in ${zone} has passed.`);
      setDragging(null);
      return;
    }
    reschedule.mutate({ targetId: dragging.target_id, when: instant });
    setDragging(null);
  }

  const dayDetail = openDay ? (byDay.get(openDay) ?? []) : [];

  const upcoming = items
    .filter((item) => new Date(item.scheduled_at) >= new Date())
    .sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at));

  return (
    <div className="space-y-4">
      {error ? <Alert tone="critical" title={error} icon={<ClockIcon size={15} />} /> : null}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Button size="icon" variant="secondary" aria-label="Previous month" onClick={() => shiftMonth(-1)}>
            <ChevronLeftIcon size={15} />
          </Button>
          <div className="relative">
            <button
              type="button"
              onClick={() => setJumping((current) => !current)}
              aria-expanded={jumping}
              className="min-w-[150px] rounded-[var(--radius-md)] px-2 py-1 text-center text-sm font-semibold transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)]"
            >
              {monthLabel}
            </button>
            {jumping ? (
              <div className="absolute left-0 top-full z-40 mt-1.5 w-[260px] animate-[fadeIn_.15s_ease-out] space-y-2 rounded-[var(--radius-lg)] border border-[var(--border-hairline)] bg-[var(--surface-1)] p-2.5 shadow-[var(--shadow-3)]">
                <div className="grid grid-cols-4 gap-1">
                  {MONTH_NAMES.map((name, index) => (
                    <button
                      key={name}
                      type="button"
                      onClick={() => setCursor(new Date(cursor.getFullYear(), index, 1))}
                      className={`rounded-[var(--radius-md)] py-1.5 text-[11px] transition-colors duration-[var(--duration-fast)] ${
                        index === cursor.getMonth()
                          ? "bg-[var(--brand)] font-medium text-[var(--brand-contrast)]"
                          : "text-[var(--ink-secondary)] hover:bg-[var(--surface-3)]"
                      }`}
                    >
                      {name.slice(0, 3)}
                    </button>
                  ))}
                </div>
                <div className="scroll-x flex gap-1 border-t border-[var(--border-hairline)] pt-2">
                  {YEARS.map((year) => (
                    <button
                      key={year}
                      type="button"
                      onClick={() => {
                        setCursor(new Date(year, cursor.getMonth(), 1));
                        setJumping(false);
                      }}
                      className={`tabular shrink-0 rounded-[var(--radius-md)] px-2 py-1 text-[11px] transition-colors duration-[var(--duration-fast)] ${
                        year === cursor.getFullYear()
                          ? "bg-[var(--brand-soft)] font-medium text-[var(--brand-ink)]"
                          : "text-[var(--ink-secondary)] hover:bg-[var(--surface-3)]"
                      }`}
                    >
                      {year}
                    </button>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
          <Button size="icon" variant="secondary" aria-label="Next month" onClick={() => shiftMonth(1)}>
            <ChevronRightIcon size={15} />
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setCursor(nowIn(zone))}>
            Today
          </Button>
          <span className="tabular ml-1 text-[11px] text-[var(--ink-muted)]">
            {formatIn(new Date(), zone, "HH:mm")} in {zone}
          </span>
        </div>
        <SegmentedControl
          value={view}
          onChange={setView}
          options={[
            { value: "month", label: "Month", icon: <CalendarIcon size={12} /> },
            { value: "list", label: "Upcoming", icon: <ClockIcon size={12} /> },
          ]}
        />
      </div>

      {view === "month" ? (
        <Card className="overflow-hidden">
          <div className="grid grid-cols-7 border-b border-[var(--border-hairline)] bg-[var(--surface-3)]">
            {DAY_NAMES.map((name) => (
              <div
                key={name}
                className="px-2 py-2 text-center text-[11px] font-medium text-[var(--ink-muted)]"
              >
                {name}
              </div>
            ))}
          </div>
          <div className="grid grid-cols-7">
            {days.map((date) => {
              const key = isoDay(date);
              const dayItems = byDay.get(key) ?? [];
              const inMonth = date.getMonth() === cursor.getMonth();
              const isToday = key === dayKeyIn(new Date(), zone);

              return (
                <div
                  key={key}
                  onDragOver={(event) => event.preventDefault()}
                  onDrop={() => onDrop(date)}
                  className={`min-h-[104px] border-b border-r border-[var(--border-hairline)] p-1.5 transition-colors duration-[var(--duration-fast)] ${
                    inMonth ? "bg-[var(--surface-1)]" : "bg-[var(--surface-inset)]"
                  } ${dragging ? "hover:bg-[var(--brand-soft)]" : ""}`}
                >
                  <button
                    type="button"
                    onClick={() => setOpenDay(key)}
                    aria-label={`Open ${formatIn(wallClockToUtc(`${key}T12:00`, zone), zone, "EEEE d MMMM yyyy")}, ${dayItems.length} scheduled`}
                    className="mb-1 flex w-full items-center justify-between rounded-[var(--radius-sm)] px-0.5 transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)]"
                  >
                    <span
                      className={`tabular inline-grid h-5 min-w-5 place-items-center rounded-full px-1 text-[11px] ${
                        isToday
                          ? "bg-[var(--brand)] font-semibold text-[var(--brand-contrast)]"
                          : inMonth
                            ? "text-[var(--ink-secondary)]"
                            : "text-[var(--ink-muted)]"
                      }`}
                    >
                      {date.getDate()}
                    </span>
                    {dayItems.length > 0 ? (
                      <span className="tabular text-[10px] text-[var(--ink-muted)]">
                        {dayItems.length}
                      </span>
                    ) : null}
                  </button>

                  <ul className="space-y-1">
                    {dayItems.slice(0, 3).map((item) => (
                      <li key={item.target_id}>
                        <Link
                          href={`/posts/${item.post_id}`}
                          draggable={item.status === "scheduled"}
                          onDragStart={() => setDragging(item)}
                          onDragEnd={() => setDragging(null)}
                          className="flex items-center gap-1 rounded-[var(--radius-sm)] px-1 py-0.5 text-[10px] transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)]"
                          style={{
                            borderLeft: `2px solid ${platformColor(item.platform)}`,
                            opacity: item.status === "published" ? 0.65 : 1,
                          }}
                          title={`${platformLabel(item.platform)} · ${STATUS_LABEL[item.status] ?? item.status} · ${formatIn(item.scheduled_at, zone, "EEE d MMM, HH:mm")} (${zone})`}
                        >
                          <span style={{ color: platformColor(item.platform) }}>
                            <PlatformIcon platform={item.platform} size={10} />
                          </span>
                          <span className="truncate">{item.title}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>

                  {dayItems.length > 3 ? (
                    <button
                      type="button"
                      onClick={() => setOpenDay(key)}
                      className="mt-1 w-full rounded-[var(--radius-sm)] px-1 py-0.5 text-left text-[10px] font-medium text-[var(--brand)] transition-colors duration-[var(--duration-fast)] hover:bg-[var(--brand-soft)]"
                    >
                      {dayItems.length - 3} more
                    </button>
                  ) : null}
                </div>
              );
            })}
          </div>
        </Card>
      ) : (
        <Card>
          {upcoming.length === 0 ? (
            <p className="px-5 py-10 text-center text-xs text-[var(--ink-muted)]">
              Nothing scheduled ahead.
            </p>
          ) : (
            <ul className="divide-y divide-[var(--border-hairline)]">
              {upcoming.map((item) => (
                <li key={item.target_id}>
                  <Link
                    href={`/posts/${item.post_id}`}
                    className="flex items-center gap-3 px-5 py-3 transition-colors hover:bg-[var(--surface-3)]"
                  >
                    <span style={{ color: platformColor(item.platform) }}>
                      <PlatformIcon platform={item.platform} size={16} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[13px] font-medium">{item.title}</span>
                      <span className="block text-[11px] text-[var(--ink-muted)]">
                        {platformLabel(item.platform)} ·{" "}
                        {formatIn(item.scheduled_at, zone, "EEE d MMM yyyy, HH:mm")}
                      </span>
                    </span>
                    <Badge tone={STATUS_TONE[item.status] ?? "neutral"}>
                      {STATUS_LABEL[item.status] ?? item.status}
                    </Badge>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      <Drawer
        open={openDay !== null}
        onClose={() => setOpenDay(null)}
        icon={<CalendarIcon size={14} />}
        title={
          openDay
            ? formatIn(wallClockToUtc(`${openDay}T12:00`, zone), zone, "EEEE d MMMM yyyy")
            : ""
        }
        description={`${dayDetail.length} scheduled in ${zone}`}
        footer={
          <Link
            href={openDay ? `/composer?date=${openDay}` : "/composer"}
            className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-[var(--radius-md)] bg-[var(--brand)] text-[13px] font-medium text-[var(--brand-contrast)] transition-colors duration-[var(--duration-fast)] hover:bg-[var(--brand-hover)]"
          >
            <ComposeIcon size={14} />
            Schedule something on this day
          </Link>
        }
      >
        {dayDetail.length === 0 ? (
          <p className="px-5 py-10 text-center text-xs text-[var(--ink-muted)]">
            Nothing is scheduled on this day.
          </p>
        ) : (
          <ul className="divide-y divide-[var(--border-hairline)]">
            {dayDetail.map((item) => (
              <li key={item.target_id}>
                <Link
                  href={`/posts/${item.post_id}`}
                  className="flex items-start gap-3 px-5 py-3 transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-2)]"
                >
                  <span
                    className="tabular mt-0.5 shrink-0 text-[11px] font-semibold"
                    style={{ color: platformColor(item.platform) }}
                  >
                    {formatIn(item.scheduled_at, zone, "HH:mm")}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[12px] font-medium">{item.title}</span>
                    <span className="mt-0.5 inline-flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)]">
                      <span style={{ color: platformColor(item.platform) }}>
                        <PlatformIcon platform={item.platform} size={11} />
                      </span>
                      {platformLabel(item.platform)}
                    </span>
                  </span>
                  <Badge tone={STATUS_TONE[item.status] ?? "neutral"}>
                    {STATUS_LABEL[item.status] ?? item.status}
                  </Badge>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Drawer>

      <TimezoneNotice timeZone={zone} />

      <div className="flex flex-wrap items-center gap-3 text-[11px] text-[var(--ink-muted)]">
        <span>Platform colours</span>
        {[...new Set(items.map((item) => item.platform))].map((platform) => (
          <span key={platform} className="inline-flex items-center gap-1.5">
            <span
              aria-hidden
              className="inline-block h-2.5 w-2.5 rounded-sm"
              style={{ background: platformColor(platform) }}
            />
            {platformLabel(platform)}
          </span>
        ))}
      </div>
    </div>
  );
}
