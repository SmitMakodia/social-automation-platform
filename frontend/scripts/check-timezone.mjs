import assert from "node:assert/strict";
import { formatInTimeZone, fromZonedTime } from "date-fns-tz";

function wallClockToUtc(local, timeZone) {
  return fromZonedTime(local, timeZone).toISOString();
}

function utcToWallClock(iso, timeZone) {
  return formatInTimeZone(new Date(iso), timeZone, "yyyy-MM-dd'T'HH:mm");
}

const cases = [
  ["2026-09-01T09:30", "UTC", "2026-09-01T09:30:00.000Z"],
  ["2026-09-01T09:30", "Asia/Kolkata", "2026-09-01T04:00:00.000Z"],
  ["2026-09-01T09:30", "Asia/Kathmandu", "2026-09-01T03:45:00.000Z"],
  ["2026-09-01T09:30", "America/New_York", "2026-09-01T13:30:00.000Z"],
  ["2026-01-15T09:30", "America/New_York", "2026-01-15T14:30:00.000Z"],
  ["2026-07-15T09:30", "Europe/Madrid", "2026-07-15T07:30:00.000Z"],
  ["2026-01-15T09:30", "Europe/Madrid", "2026-01-15T08:30:00.000Z"],
  ["2026-09-01T09:30", "Pacific/Kiritimati", "2026-08-31T19:30:00.000Z"],
  ["2026-09-01T09:30", "Pacific/Midway", "2026-09-01T20:30:00.000Z"],
];

for (const [local, zone, expected] of cases) {
  const actual = wallClockToUtc(local, zone);
  assert.equal(
    actual,
    expected,
    `${local} in ${zone} should be ${expected} but produced ${actual}`,
  );
}

const summer = wallClockToUtc("2026-07-15T12:00", "America/New_York");
const winter = wallClockToUtc("2026-01-15T12:00", "America/New_York");
assert.notEqual(
  summer.slice(11, 16),
  winter.slice(11, 16),
  "the same wall clock in summer and winter must land on different UTC instants, or DST is being ignored",
);

for (const zone of [
  "UTC",
  "Europe/Madrid",
  "America/New_York",
  "Asia/Kolkata",
  "Asia/Kathmandu",
  "Australia/Sydney",
  "Pacific/Chatham",
  "America/Sao_Paulo",
]) {
  const original = "2026-05-20T14:45";
  const roundTripped = utcToWallClock(wallClockToUtc(original, zone), zone);
  assert.equal(
    roundTripped,
    original,
    `round trip through ${zone} lost the wall clock: ${original} became ${roundTripped}`,
  );
}

const instant = "2026-03-10T02:30:00.000Z";
assert.equal(utcToWallClock(instant, "UTC"), "2026-03-10T02:30");
assert.equal(utcToWallClock(instant, "Asia/Kolkata"), "2026-03-10T08:00");
assert.equal(
  utcToWallClock(instant, "America/Los_Angeles"),
  "2026-03-09T19:30",
  "10 March 2026 is already PDT at UTC-7, not PST at UTC-8",
);

const dayBefore = utcToWallClock(instant, "America/Los_Angeles").slice(0, 10);
assert.equal(
  dayBefore,
  "2026-03-09",
  "a UTC instant early in the day must fall on the previous calendar day in western zones, " +
    "which is what makes calendar bucketing timezone-dependent",
);

const machineZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
const naive = new Date("2026-09-01T09:30").toISOString();

const spread = [
  "Pacific/Kiritimati",
  "Asia/Kolkata",
  "Europe/Madrid",
  "UTC",
  "America/New_York",
  "Pacific/Midway",
];
const differing = spread.filter(
  (zone) => wallClockToUtc("2026-09-01T09:30", zone) !== naive,
);

assert.ok(
  differing.length >= spread.length - 1,
  "a naive Date parse reads the wall clock in the machine's own zone, so it must disagree with " +
    `every zone except the machine's own. It matched ${spread.length - differing.length} of ` +
    `${spread.length}, which means the conversion is not zone-aware.`,
);

console.log(
  `Timezone check passed: ${cases.length} conversions, DST transitions, ` +
    `8 round trips, and calendar day boundaries. Machine zone is ${machineZone}.`,
);
