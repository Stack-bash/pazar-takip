"""Number/date formatting and a simple ASCII table helper."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone


def format_number(value: int | float, decimals: int = 0) -> str:
    """Formats with commas for thousands and a dot for decimals: 3677 -> '3,677'."""
    text = f"{value:,.{decimals}f}"
    return text


def format_signed(value: int | float, decimals: int = 0) -> str:
    """Puts a '+' before non-negative numbers: 1470 -> '+1,470', -120 -> '-120'."""
    sign = "-" if value < 0 else "+"
    return sign + format_number(abs(value), decimals)


def format_percent(value: float) -> str:
    """40.0 -> '+40.0%', -5.26 -> '-5.3%'."""
    if abs(value) < 0.05:
        value = 0.0
    return f"{value:+.1f}%"


def format_rate(value: float) -> str:
    """8.0 -> '8', 2.5 -> '2.5'."""
    if float(value).is_integer():
        return format_number(int(value))
    return format_number(value, 1)


def format_date(value: datetime | None) -> str:
    return "-" if value is None else value.strftime("%Y-%m-%d %H:%M")


def format_age(value: datetime | None, now: datetime | None = None) -> str:
    """Describes in a short way how stale the data is."""
    if value is None:
        return "-"
    if now is None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
    seconds = int((now - value).total_seconds())
    if seconds < 60:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 48:
        return f"{hours}h ago"
    return f"{hours // 24}d ago"


def draw_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    aligns: Sequence[str] | None = None,
) -> str:
    """Renders headers and rows as a plain ASCII table with aligned columns."""
    column_count = len(headers)
    if aligns is None:
        aligns = ["l"] * column_count
    if len(aligns) != column_count:
        raise ValueError("aligns must have the same length as headers.")

    widths = [len(header) for header in headers]
    for row in rows:
        if len(row) != column_count:
            raise ValueError("Each row must contain one cell per header.")
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def align(cell: str, width: int, mode: str) -> str:
        if mode == "r":
            return cell.rjust(width)
        if mode == "c":
            return cell.center(width)
        return cell.ljust(width)

    def row_text(cells: Sequence[str]) -> str:
        parts: list[str] = []
        for i, cell in enumerate(cells):
            part = align(cell, widths[i], aligns[i])
            if i == column_count - 1:
                part = part.rstrip()
            parts.append(part)
        return " | ".join(parts)

    lines = [row_text([str(header) for header in headers])]
    lines.append("-+-".join("-" * width for width in widths))
    for row in rows:
        lines.append(row_text([str(cell) for cell in row]))
    return "\n".join(lines)
