from __future__ import annotations

from datetime import datetime, timedelta, timezone

_MAX_LOOKAHEAD_MINUTES = 366 * 24 * 60


def _parse_field(field: str, min_val: int, max_val: int) -> set[int]:
    values: set[int] = set()
    for part in field.split(","):
        part = part.strip()
        if not part:
            raise ValueError(f"empty cron field segment in {field!r}")
        if "/" in part:
            range_part, step_str = part.split("/", 1)
            if not step_str.isdigit() or int(step_str) <= 0:
                raise ValueError(f"invalid cron step in {part!r}")
            step = int(step_str)
        else:
            range_part = part
            step = 1

        if range_part == "*":
            start, end = min_val, max_val
        elif "-" in range_part:
            start_s, end_s = range_part.split("-", 1)
            if not (start_s.isdigit() and end_s.isdigit()):
                raise ValueError(f"invalid cron range in {part!r}")
            start, end = int(start_s), int(end_s)
        else:
            if not range_part.isdigit():
                raise ValueError(f"invalid cron value in {part!r}")
            start = int(range_part)
            end = max_val if "/" in part else start

        if start < min_val or end > max_val or start > end:
            raise ValueError(f"cron value out of range [{min_val}, {max_val}]: {part!r}")
        values.update(range(start, end + 1, step))

    if not values:
        raise ValueError(f"no values parsed from cron field {field!r}")
    return values


def parse_cron(expr: str) -> tuple[set[int], set[int], set[int], set[int], set[int]]:
    """Parse a standard 5-field cron expression (minute hour dom month dow)."""
    parts = expr.strip().split()
    if len(parts) != 5:
        raise ValueError(f"expected 5-field cron expression, got {expr!r}")
    minutes = _parse_field(parts[0], 0, 59)
    hours = _parse_field(parts[1], 0, 23)
    doms = _parse_field(parts[2], 1, 31)
    months = _parse_field(parts[3], 1, 12)
    raw_dows = _parse_field(parts[4], 0, 7)
    dows = {6 if d in (0, 7) else d - 1 for d in raw_dows}
    return minutes, hours, doms, months, dows


def compute_next_run(expr: str, after: datetime | None = None) -> datetime:
    """Compute the next UTC timestamp matching a 5-field cron expression."""
    minutes, hours, doms, months, dows = parse_cron(expr)
    parts = expr.strip().split()
    dom_wildcard = parts[2] == "*"
    dow_wildcard = parts[4] == "*"

    if after is None:
        base = datetime.now(timezone.utc)
    elif after.tzinfo is None:
        base = after.replace(tzinfo=timezone.utc)
    else:
        base = after.astimezone(timezone.utc)

    candidate = base.replace(second=0, microsecond=0) + timedelta(minutes=1)
    checked = 0
    while checked < _MAX_LOOKAHEAD_MINUTES:
        if candidate.month not in months:
            if candidate.month == 12:
                next_month = candidate.replace(year=candidate.year + 1, month=1, day=1, hour=0, minute=0)
            else:
                next_month = candidate.replace(month=candidate.month + 1, day=1, hour=0, minute=0)
            checked += int((next_month - candidate).total_seconds() // 60)
            candidate = next_month
            continue

        dom_match = candidate.day in doms
        dow_match = candidate.weekday() in dows
        if dom_wildcard and dow_wildcard:
            day_ok = True
        elif dom_wildcard:
            day_ok = dow_match
        elif dow_wildcard:
            day_ok = dom_match
        else:
            day_ok = dom_match or dow_match

        if not day_ok:
            next_day = (candidate + timedelta(days=1)).replace(hour=0, minute=0)
            checked += int((next_day - candidate).total_seconds() // 60)
            candidate = next_day
            continue

        if candidate.hour not in hours:
            next_hour = (candidate + timedelta(hours=1)).replace(minute=0)
            checked += int((next_hour - candidate).total_seconds() // 60)
            candidate = next_hour
            continue

        if candidate.minute in minutes:
            return candidate

        candidate += timedelta(minutes=1)
        checked += 1

    raise ValueError(f"cron expression has no matching time within 1 year: {expr!r}")
