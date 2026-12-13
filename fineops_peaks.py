"""Timestamped peak samples, calendar-day storage and honest coverage diagnostics."""
from __future__ import annotations

import datetime as dt
import math

TZ = dt.timezone(dt.timedelta(hours=8))
USER_GAP_SECONDS = 1800
USER_START_SECONDS = 900


class PressureResult(tuple):
    def __new__(cls, peak, count, first, last, points):
        result = super().__new__(cls, (peak, count, first, last))
        result.samples = points
        return result


def millis(value):
    try:
        number = float(value)
        if not math.isfinite(number) or number <= 0:
            return None
        return int(number if number > 100_000_000_000 else number * 1000)
    except (ValueError, TypeError, OverflowError):
        return None


def iso(stamp):
    return dt.datetime.fromtimestamp(stamp / 1000, TZ).isoformat(timespec="milliseconds" if stamp % 1000 else "seconds")


def samples(rows):
    """Normalize, sort and deduplicate; a duplicate cannot erase an observed peak."""
    points = {}
    for row in rows or []:
        if not isinstance(row, (list, tuple)) or len(row) < 2:
            continue
        stamp = millis(row[0])
        try:
            value = float(row[1])
        except (ValueError, TypeError):
            continue
        if stamp is not None and math.isfinite(value):
            points[stamp] = max(value, points.get(stamp, value))
    return [[stamp, value] for stamp, value in sorted(points.items())]


def merge_samples(store, env, rows, collected_at, gap_seconds):
    """Split actual samples at Beijing midnight; keep legacy maxima separately."""
    by_day = {}
    for stamp, value in samples(rows):
        by_day.setdefault(iso(stamp)[:10], []).append([stamp, value])
    for day, incoming in by_day.items():
        record = store.setdefault(day, {})
        old = record.get(env)
        entry = dict(old) if isinstance(old, dict) else {}
        if old is not None and not entry.get("samples"):
            entry["legacy"] = {"v": old.get("v"), "t": old.get("t")} if isinstance(old, dict) else {"v": old, "t": None}
        points = samples(entry.get("samples", []) + incoming)
        best = max(points, key=lambda point: point[1])
        entry.update(v=int(round(best[1])), t=collected_at, samples=points,
                     first=iso(points[0][0]), last=iso(points[-1][0]),
                     peak_at=iso(best[0]), gap_seconds=int(gap_seconds),
                     precision="timestamped_samples", schema=2)
        record[env] = entry
    return len(by_day)


def sample_coverage(store, env, start, end, *, online_users=None):
    def stamp(value):
        if value.tzinfo is None:
            value = value.replace(tzinfo=TZ)
        return int(value.timestamp() * 1000)
    lo, hi = stamp(start), stamp(end)
    rows, tolerances = [], []
    for day in store.values():
        entry = (day or {}).get(env)
        if isinstance(entry, dict) and entry.get("samples"):
            selected = [p for p in samples(entry["samples"]) if lo <= p[0] <= hi]
            rows.extend(selected)
            if selected:
                tolerances.append(max(1, int(entry.get("gap_seconds", 300))))
    if online_users is not None:
        # Only timestamped observations can fill gaps. Never persist this temporary union.
        rows.extend(p for p in online_users if lo <= p[0] <= hi)
        tolerances.append(USER_GAP_SECONDS)
    points = samples(rows)
    tolerance = min(tolerances or [300]) * 1000
    boundaries = [lo, *(p[0] for p in points), hi]
    first_limit = min(tolerance, USER_START_SECONDS * 1000) if online_users is not None else tolerance
    intervals = [(a, b) for i, (a, b) in enumerate(zip(boundaries, boundaries[1:]))
                 if b - a > (first_limit if i == 0 else tolerance)]
    gaps = [[iso(a), iso(b)] for a, b in intervals]
    missing_seconds = sum((b - a) / 1000 for a, b in intervals)
    best = max(points, key=lambda p: p[1]) if points else None
    return dict(max=int(round(best[1])) if best else None, peak_at=iso(best[0]) if best else None,
                first=iso(points[0][0]) if points else None, last=iso(points[-1][0]) if points else None,
                samples=len(points), sample_days=sorted({iso(p[0])[:10] for p in points}),
                gaps=gaps, missing_seconds=missing_seconds,
                complete=len(points) >= 2 and not gaps,
                range_start=iso(lo), range_end=iso(hi), precision="timestamped_samples")


def describe_day(store, day, env):
    start = dt.datetime.fromisoformat(day).replace(tzinfo=TZ)
    coverage = sample_coverage(store, env, start, start + dt.timedelta(days=1, seconds=-1))
    if coverage["samples"]:
        return coverage
    return None
