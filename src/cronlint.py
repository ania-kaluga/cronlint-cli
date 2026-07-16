"""Static analysis for crontab files.

Cronlint reads a crontab, expands each five-field expression into the set
of minutes at which it fires, and reports entries whose schedules collide
or run within a configurable window of each other.
"""

from __future__ import annotations

import argparse
import bisect
import json
import sys
from dataclasses import dataclass
from pathlib import Path

FIELD_SPECS = (
    ("minute", 0, 59),
    ("hour", 0, 23),
    ("day_of_month", 1, 31),
    ("month", 1, 12),
    ("day_of_week", 0, 6),
)

MACROS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}

MINUTES_PER_DAY = 24 * 60


class CronSyntaxError(ValueError):
    """Raised when a field or a whole line cannot be interpreted."""

    def __init__(self, message: str, line_no: int | None = None) -> None:
        self.line_no = line_no
        super().__init__(f"line {line_no}: {message}" if line_no else message)


def _to_int(text: str, name: str, line_no: int | None) -> int:
    if not text.isdigit():
        raise CronSyntaxError(f"{name} expects a number, got {text!r}", line_no)
    return int(text)


def parse_field(text: str, low: int, high: int, name: str, line_no: int | None = None) -> frozenset[int]:
    """Expand one field such as ``*/15`` or ``1-5`` into concrete values."""
    values: set[int] = set()
    for chunk in text.split(","):
        chunk = chunk.strip()
        if not chunk:
            raise CronSyntaxError(f"empty item in {name}", line_no)
        body = chunk
        step = 1
        if "/" in chunk:
            body, _, step_text = chunk.partition("/")
            step = _to_int(step_text, f"step for {name}", line_no)
            if step == 0:
                raise CronSyntaxError(f"step for {name} must be positive", line_no)
        if body == "*":
            start, end = low, high
        elif "-" in body:
            start_text, _, end_text = body.partition("-")
            start = _to_int(start_text, name, line_no)
            end = _to_int(end_text, name, line_no)
        else:
            start = end = _to_int(body, name, line_no)
        if start < low or end > high:
            raise CronSyntaxError(f"{name} outside {low}-{high}: {body!r}", line_no)
        if start > end:
            raise CronSyntaxError(f"{name} range is reversed: {body!r}", line_no)
        values.update(range(start, end + 1, step))
    return frozenset(values)


@dataclass(frozen=True)
class CronEntry:
    """One scheduled command with its already expanded field values."""

    line_no: int
    command: str
    source: str
    fields: dict[str, frozenset[int]]

    def minutes_of_day(self) -> frozenset[int]:
        """Return every minute offset at which the entry can fire."""
        return frozenset(
            hour * 60 + minute
            for hour in self.fields["hour"]
            for minute in self.fields["minute"]
        )


def parse_line(raw: str, line_no: int) -> CronEntry | None:
    """Turn a single line into an entry, or return None for blanks and comments."""
    text = raw.strip()
    if not text or text.startswith("#"):
        return None
    if text.startswith("@"):
        macro, _, command = text.partition(" ")
        if macro not in MACROS:
            raise CronSyntaxError(f"unknown macro {macro!r}", line_no)
        if not command.strip():
            raise CronSyntaxError("macro without a command", line_no)
        text = f"{MACROS[macro]} {command.strip()}"
    parts = text.split(None, 5)
    if len(parts) < 6:
        raise CronSyntaxError("expected five fields and a command", line_no)
    fields = {}
    for index, (name, low, high) in enumerate(FIELD_SPECS):
        fields[name] = parse_field(parts[index], low, high, name, line_no)
    return CronEntry(line_no, parts[5].strip(), " ".join(parts[:5]), fields)


def parse_text(text: str) -> list[CronEntry]:
    """Parse a whole crontab, keeping source line numbers for reporting."""
    entries = []
    for number, raw in enumerate(text.splitlines(), start=1):
        entry = parse_line(raw, number)
        if entry is not None:
            entries.append(entry)
    return entries


def _distance(first: int, second: int) -> int:
    gap = abs(first - second) % MINUTES_PER_DAY
    return min(gap, MINUTES_PER_DAY - gap)


def _closest_gap(first: list[int], second: list[int]) -> int:
    best = MINUTES_PER_DAY
    for value in first:
        position = bisect.bisect_left(second, value)
        for index in (position - 1, position):
            if 0 <= index < len(second):
                best = min(best, _distance(value, second[index]))
    return best


def find_conflicts(entries: list[CronEntry], window: int = 0) -> list[dict]:
    """Compare every pair of entries and describe the ones that overlap."""
    report = []
    for index, first in enumerate(entries):
        first_minutes = sorted(first.minutes_of_day())
        for second in entries[index + 1:]:
            second_minutes = sorted(second.minutes_of_day())
            shared = set(first_minutes) & set(second_minutes)
            pair = [first.line_no, second.line_no]
            if shared:
                report.append({
                    "kind": "collision",
                    "lines": pair,
                    "commands": [first.command, second.command],
                    "count": len(shared),
                    "minutes": sorted(shared)[:8],
                })
                continue
            gap = _closest_gap(first_minutes, second_minutes)
            if window and gap <= window:
                report.append({
                    "kind": "near",
                    "lines": pair,
                    "commands": [first.command, second.command],
                    "gap": gap,
                })
    return report


def render_report(entries: list[CronEntry], conflicts: list[dict], window: int) -> str:
    """Build the human readable summary printed by the CLI."""
    lines = [f"checked {len(entries)} entries, window {window} minute(s)"]
    if not conflicts:
        lines.append("no overlapping schedules found")
        return "\n".join(lines)
    for item in conflicts:
        pair = " and ".join(f"line {number}" for number in item["lines"])
        if item["kind"] == "collision":
            lines.append(f"{pair} collide on {item['count']} minute(s)")
        else:
            lines.append(f"{pair} run {item['gap']} minute(s) apart")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cronlint",
        description="Report overlapping or invalid schedules in a crontab file.",
    )
    parser.add_argument("path", type=Path, help="crontab file to inspect")
    parser.add_argument("--window", type=int, default=0, help="minutes of tolerated spacing")
    parser.add_argument("--json", action="store_true", help="emit a machine readable report")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.window < 0:
        print("window must be zero or positive", file=sys.stderr)
        return 2
    try:
        entries = parse_text(args.path.read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"cannot read {args.path}: {exc}", file=sys.stderr)
        return 2
    except CronSyntaxError as exc:
        print(f"syntax error: {exc}", file=sys.stderr)
        return 2
    conflicts = find_conflicts(entries, args.window)
    if args.json:
        print(json.dumps({"entries": len(entries), "conflicts": conflicts}, indent=2))
    else:
        print(render_report(entries, conflicts, args.window))
    return 1 if conflicts else 0


if __name__ == "__main__":
    raise SystemExit(main())
