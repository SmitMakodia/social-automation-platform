import { formatInTimeZone, fromZonedTime, toZonedTime } from "date-fns-tz";

export type TimezoneOption = {
  name: string;
  region: string;
  city: string;
  offset_minutes: number;
  offset_label: string;
  current_time: string;
};

export type TimezoneDetail = {
  name: string;
  offset_minutes: number;
  offset_label: string;
  abbreviation: string;
  current_time: string;
  is_dst: boolean;
};

export function browserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch {
    return "UTC";
  }
}

export function wallClockToUtc(local: string, timeZone: string): string {
  if (!local) return "";
  return fromZonedTime(local, timeZone).toISOString();
}

export function utcToWallClock(iso: string | Date, timeZone: string): string {
  if (!iso) return "";
  const date = typeof iso === "string" ? new Date(iso) : iso;
  return formatInTimeZone(date, timeZone, "yyyy-MM-dd'T'HH:mm");
}

export function formatIn(
  iso: string | Date | null | undefined,
  timeZone: string,
  pattern = "d MMM yyyy, HH:mm",
): string {
  if (!iso) return "—";
  const date = typeof iso === "string" ? new Date(iso) : iso;
  if (Number.isNaN(date.getTime())) return "—";
  return formatInTimeZone(date, timeZone, pattern);
}

export function dayKeyIn(iso: string | Date, timeZone: string): string {
  const date = typeof iso === "string" ? new Date(iso) : iso;
  return formatInTimeZone(date, timeZone, "yyyy-MM-dd");
}

export function hourIn(iso: string | Date, timeZone: string): number {
  const date = typeof iso === "string" ? new Date(iso) : iso;
  return Number(formatInTimeZone(date, timeZone, "H"));
}

export function nowIn(timeZone: string): Date {
  return toZonedTime(new Date(), timeZone);
}

export function offsetLabel(timeZone: string, at: Date = new Date()): string {
  const raw = formatInTimeZone(at, timeZone, "xxx");
  return raw === "Z" ? "UTC+00:00" : `UTC${raw}`;
}

export function abbreviation(timeZone: string, at: Date = new Date()): string {
  return formatInTimeZone(at, timeZone, "zzz");
}

export function isSameZoneAsBrowser(timeZone: string): boolean {
  return browserTimezone() === timeZone;
}

export function minimumWallClock(timeZone: string, minutesAhead = 5): string {
  const target = new Date(Date.now() + minutesAhead * 60_000);
  return utcToWallClock(target, timeZone);
}

export function describeDifference(timeZone: string): string | null {
  const browser = browserTimezone();
  if (browser === timeZone) return null;

  const now = new Date();
  const workspaceOffset = Number(formatInTimeZone(now, timeZone, "xxx").replace(":", "")) || 0;
  const browserOffset = Number(formatInTimeZone(now, browser, "xxx").replace(":", "")) || 0;
  const diffHours = Math.round((workspaceOffset - browserOffset) / 100);

  if (diffHours === 0) return `Your device is on ${browser}, which is currently the same time.`;
  const direction = diffHours > 0 ? "ahead of" : "behind";
  const magnitude = Math.abs(diffHours);
  return `Times are shown in ${timeZone}, ${magnitude} hour${magnitude === 1 ? "" : "s"} ${direction} your device (${browser}).`;
}

export function groupByRegion(zones: TimezoneOption[]): Map<string, TimezoneOption[]> {
  const grouped = new Map<string, TimezoneOption[]>();
  for (const zone of zones) {
    const list = grouped.get(zone.region) ?? [];
    list.push(zone);
    grouped.set(zone.region, list);
  }
  for (const list of grouped.values()) {
    list.sort((a, b) => a.city.localeCompare(b.city));
  }
  return new Map([...grouped.entries()].sort((a, b) => a[0].localeCompare(b[0])));
}

export function searchZones(zones: TimezoneOption[], term: string): TimezoneOption[] {
  const needle = term.trim().toLowerCase();
  if (!needle) return zones;
  return zones.filter(
    (zone) =>
      zone.name.toLowerCase().includes(needle) ||
      zone.city.toLowerCase().includes(needle) ||
      zone.region.toLowerCase().includes(needle) ||
      zone.offset_label.toLowerCase().includes(needle),
  );
}
