"use client";

import { useQuery } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";

import { CheckIcon, ChevronDownIcon, ClockIcon, GlobeIcon, SearchIcon } from "@/components/icons";
import { Badge, Input, Spinner } from "@/components/ui";
import { apiFetch } from "@/lib/api-client";
import { cn } from "@/lib/cn";
import {
  browserTimezone,
  groupByRegion,
  searchZones,
  type TimezoneDetail,
  type TimezoneOption,
} from "@/lib/timezone";

type Response = {
  current: TimezoneDetail;
  summary: {
    database_version: string;
    total: number;
    canonical: number;
    legacy: number;
    distinct_offsets: number;
  };
  zones: (TimezoneOption & { abbreviation: string; is_dst: boolean; is_legacy: boolean })[];
};

export function TimezoneSelect({
  value,
  onChange,
  disabled,
}: {
  value: string;
  onChange: (next: string) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [term, setTerm] = useState("");
  const [showLegacy, setShowLegacy] = useState(false);
  const searchRef = useRef<HTMLInputElement>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["timezones"],
    queryFn: () => apiFetch<Response>("/settings/timezones"),
    staleTime: 10 * 60_000,
  });

  const zones = data?.zones ?? [];
  const selected = zones.find((zone) => zone.name === value);
  const device = browserTimezone();

  const filtered = useMemo(() => {
    const base = showLegacy ? zones : zones.filter((zone) => !zone.is_legacy);
    return searchZones(base, term);
  }, [zones, term, showLegacy]);

  const grouped = useMemo(() => groupByRegion(filtered), [filtered]);

  return (
    <div className="relative">
      <button
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => {
          setOpen((current) => !current);
          window.setTimeout(() => searchRef.current?.focus(), 30);
        }}
        className="flex h-9 w-full items-center justify-between gap-2 rounded-[var(--radius-md)] border border-[var(--border-hairline)] bg-[var(--surface-2)] px-3 text-left text-[13px] transition-colors duration-[var(--duration-fast)] hover:border-[var(--border-strong)] disabled:opacity-60"
      >
        <span className="flex min-w-0 items-center gap-2">
          <GlobeIcon size={14} />
          <span className="truncate">{value}</span>
        </span>
        <span className="flex shrink-0 items-center gap-2">
          {selected ? (
            <span className="tabular text-[11px] text-[var(--ink-muted)]">
              {selected.offset_label} · {selected.current_time}
            </span>
          ) : null}
          <ChevronDownIcon size={14} />
        </span>
      </button>

      {open ? (
        <>
          <div
            className="fixed inset-0 z-30"
            onClick={() => setOpen(false)}
            aria-hidden
          />
          <div className="absolute z-40 mt-1 w-full overflow-hidden rounded-[var(--radius-lg)] border border-[var(--border-hairline)] bg-[var(--surface-1)] shadow-[var(--shadow-3)]">
            <div className="space-y-2 border-b border-[var(--border-hairline)] p-2.5">
              <div className="relative">
                <span className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--ink-muted)]">
                  <SearchIcon size={14} />
                </span>
                <Input
                  ref={searchRef}
                  value={term}
                  onChange={(event) => setTerm(event.target.value)}
                  placeholder="Search city, region or offset"
                  className="pl-8"
                />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] text-[var(--ink-muted)]">
                <span>
                  {filtered.length} of {data?.summary.total ?? 0} zones
                  {data ? ` · IANA ${data.summary.database_version}` : ""}
                </span>
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={showLegacy}
                    onChange={(event) => setShowLegacy(event.target.checked)}
                    className="accent-[var(--brand)]"
                  />
                  Include legacy and alias names
                </label>
              </div>
            </div>

            <div className="max-h-[320px] overflow-y-auto">
              {isLoading ? (
                <div className="flex items-center justify-center gap-2 py-8 text-xs text-[var(--ink-muted)]">
                  <Spinner /> Loading the timezone database
                </div>
              ) : filtered.length === 0 ? (
                <p className="px-3 py-8 text-center text-xs text-[var(--ink-muted)]">
                  No zone matches that search.
                </p>
              ) : (
                [...grouped.entries()].map(([region, list]) => (
                  <div key={region}>
                    <p className="sticky top-0 bg-[var(--surface-3)] px-3 py-1 text-[10px] font-medium uppercase tracking-wide text-[var(--ink-muted)]">
                      {region}
                    </p>
                    <ul role="listbox">
                      {list.map((zone) => {
                        const active = zone.name === value;
                        return (
                          <li key={zone.name}>
                            <button
                              type="button"
                              role="option"
                              aria-selected={active}
                              onClick={() => {
                                onChange(zone.name);
                                setOpen(false);
                                setTerm("");
                              }}
                              className={cn(
                                "flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs transition-colors duration-[var(--duration-fast)] hover:bg-[var(--surface-3)]",
                                active && "bg-[var(--brand-soft)] text-[var(--brand-ink)]",
                              )}
                            >
                              <span className="w-3.5 shrink-0">
                                {active ? <CheckIcon size={12} /> : null}
                              </span>
                              <span className="min-w-0 flex-1 truncate">
                                {zone.city}
                                {zone.name === device ? (
                                  <span className="ml-1.5 text-[10px] text-[var(--ink-muted)]">
                                    your device
                                  </span>
                                ) : null}
                              </span>
                              <span className="tabular shrink-0 text-[10px] text-[var(--ink-muted)]">
                                {zone.current_time}
                              </span>
                              <span className="tabular w-[74px] shrink-0 text-right text-[10px] text-[var(--ink-muted)]">
                                {zone.offset_label}
                              </span>
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                ))
              )}
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}

export function TimezoneNotice({ timeZone }: { timeZone: string }) {
  const device = browserTimezone();
  if (device === timeZone) return null;

  return (
    <p className="inline-flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)]">
      <ClockIcon size={12} />
      All times are shown in {timeZone}. Your device is on {device}.
    </p>
  );
}

export function TimezoneBadge({ timeZone }: { timeZone: string }) {
  const { data } = useQuery({
    queryKey: ["timezones"],
    queryFn: () => apiFetch<Response>("/settings/timezones"),
    staleTime: 10 * 60_000,
  });
  const zone = data?.zones.find((entry) => entry.name === timeZone);
  if (!zone) return null;

  return (
    <Badge tone="neutral" icon={<ClockIcon size={11} />}>
      {timeZone} · {zone.offset_label}
      {zone.is_dst ? " · DST" : ""}
    </Badge>
  );
}
