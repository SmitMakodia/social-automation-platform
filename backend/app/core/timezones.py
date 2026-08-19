from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

from app.core.errors import ValidationError

CANONICAL_REGIONS = frozenset(
    {
        "Africa",
        "America",
        "Antarctica",
        "Arctic",
        "Asia",
        "Atlantic",
        "Australia",
        "Europe",
        "Indian",
        "Pacific",
    }
)

LEGACY_REGIONS = frozenset(
    {"Brazil", "Canada", "Chile", "Etc", "Mexico", "SystemV", "US"}
)

_cache: dict[str, object] = {}


def _offset_minutes(name: str, moment: datetime) -> int:
    offset = moment.astimezone(ZoneInfo(name)).utcoffset()
    return int(offset.total_seconds() // 60) if offset else 0


def format_offset(minutes: int) -> str:
    sign = "+" if minutes >= 0 else "-"
    total = abs(minutes)
    return f"UTC{sign}{total // 60:02d}:{total % 60:02d}"


def is_valid(name: str) -> bool:
    if not name:
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return False
    return True


def validate(name: str) -> str:
    if not is_valid(name):
        raise ValidationError(
            f"Unknown timezone: {name}",
            details={"field": "timezone", "hint": "Use an IANA name such as Europe/Madrid"},
        )
    return name


def all_names() -> list[str]:
    return sorted(available_timezones())


def _classify(name: str) -> tuple[str, str, bool]:
    region, separator, city = name.partition("/")
    if not separator:
        return "Other", name.replace("_", " "), True
    if region in CANONICAL_REGIONS:
        return region, city.replace("_", " ").replace("/", " - "), False
    if region in LEGACY_REGIONS:
        return region, city.replace("_", " ").replace("/", " - "), True
    return region, city.replace("_", " ").replace("/", " - "), True


def catalogue() -> list[dict[str, object]]:
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H")
    cached = _cache.get(stamp)
    if cached is not None:
        return cached

    moment = datetime.now(UTC)
    entries: list[dict[str, object]] = []

    for name in available_timezones():
        try:
            zone = ZoneInfo(name)
            local = moment.astimezone(zone)
            minutes = _offset_minutes(name, moment)
        except Exception:
            continue

        region, city, is_legacy = _classify(name)
        entries.append(
            {
                "name": name,
                "region": region,
                "city": city,
                "offset_minutes": minutes,
                "offset_label": format_offset(minutes),
                "abbreviation": local.strftime("%Z"),
                "current_time": local.strftime("%H:%M"),
                "is_dst": bool(local.dst()),
                "is_legacy": is_legacy,
            }
        )

    entries.sort(key=lambda item: (item["offset_minutes"], item["name"]))
    _cache.clear()
    _cache[stamp] = entries
    return entries


def describe(name: str) -> dict[str, object]:
    validate(name)
    moment = datetime.now(UTC)
    zone = ZoneInfo(name)
    local = moment.astimezone(zone)
    minutes = _offset_minutes(name, moment)
    region, city, is_legacy = _classify(name)
    return {
        "name": name,
        "region": region,
        "city": city,
        "offset_minutes": minutes,
        "offset_label": format_offset(minutes),
        "abbreviation": local.strftime("%Z"),
        "current_time": local.isoformat(),
        "is_dst": bool(local.dst()),
        "is_legacy": is_legacy,
    }


def database_version() -> str:
    try:
        import tzdata

        return tzdata.IANA_VERSION
    except Exception:
        return "system"


def summary() -> dict[str, object]:
    zones = catalogue()
    regions: dict[str, int] = {}
    for zone in zones:
        region = str(zone["region"])
        regions[region] = regions.get(region, 0) + 1
    return {
        "database_version": database_version(),
        "total": len(zones),
        "canonical": sum(1 for zone in zones if not zone["is_legacy"]),
        "legacy": sum(1 for zone in zones if zone["is_legacy"]),
        "regions": dict(sorted(regions.items())),
        "distinct_offsets": len({zone["offset_minutes"] for zone in zones}),
    }


def _self_check() -> None:
    assert is_valid("UTC")
    assert is_valid("Europe/Madrid")
    assert is_valid("Asia/Kolkata")
    assert not is_valid("Mars/Olympus")
    assert not is_valid("")

    try:
        validate("Nope/Nowhere")
    except ValidationError as exc:
        assert exc.details["field"] == "timezone"
    else:
        raise AssertionError("an unknown timezone must be rejected")

    assert format_offset(0) == "UTC+00:00"
    assert format_offset(330) == "UTC+05:30"
    assert format_offset(-300) == "UTC-05:00"
    assert format_offset(-210) == "UTC-03:30"
    assert format_offset(825) == "UTC+13:45"

    zones = catalogue()
    names = {zone["name"] for zone in zones}

    assert names == available_timezones(), (
        "the catalogue must expose every zone the tz database knows, with nothing filtered out"
    )
    assert len(zones) >= 590, f"expected the full IANA set, got {len(zones)}"

    for expected in (
        "UTC",
        "Europe/Madrid",
        "America/New_York",
        "Asia/Kolkata",
        "Australia/Sydney",
        "Pacific/Chatham",
        "Pacific/Kiritimati",
        "Asia/Kathmandu",
        "Antarctica/Troll",
        "America/Argentina/Buenos_Aires",
        "Etc/GMT+12",
        "US/Pacific",
        "Japan",
        "EST",
        "Israel",
        "W-SU",
        "Greenwich",
    ):
        assert expected in names, f"{expected} is missing from the catalogue"

    offsets = [zone["offset_minutes"] for zone in zones]
    assert offsets == sorted(offsets), "the catalogue must be sorted by offset"

    lookup = {zone["name"]: zone for zone in zones}
    assert lookup["Asia/Kolkata"]["offset_label"] == "UTC+05:30"
    assert lookup["Asia/Kathmandu"]["offset_label"] == "UTC+05:45"
    assert lookup["Pacific/Chatham"]["offset_label"] in {"UTC+12:45", "UTC+13:45"}
    assert lookup["Asia/Kolkata"]["city"] == "Kolkata"
    assert lookup["America/Argentina/Buenos_Aires"]["city"] == "Argentina - Buenos Aires"

    assert lookup["Europe/Madrid"]["is_legacy"] is False
    assert lookup["US/Pacific"]["is_legacy"] is True
    assert lookup["EST"]["is_legacy"] is True
    assert lookup["EST"]["region"] == "Other"

    stats = summary()
    assert stats["total"] == len(zones)
    assert stats["canonical"] + stats["legacy"] == stats["total"]
    assert stats["distinct_offsets"] >= 30
    assert "Europe" in stats["regions"]

    described = describe("Pacific/Kiritimati")
    assert described["offset_label"] == "UTC+14:00", "the eastern extreme must survive"
    assert describe("Etc/GMT+12")["offset_label"] == "UTC-12:00", (
        "Etc zones invert their sign, which is a classic source of off-by-a-day bugs"
    )

    print(
        f"timezones self-check passed: {stats['total']} zones "
        f"({stats['canonical']} canonical, {stats['legacy']} legacy) "
        f"across {stats['distinct_offsets']} distinct offsets"
    )


if __name__ == "__main__":
    _self_check()
