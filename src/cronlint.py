"""Parsing helpers for crontab files.

The first cut of cronlint understands the five-field syntax and the common
macros. Schedule comparison and the command line interface arrive later.
"""

from __future__ import annotations

from dataclasses import dataclass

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
