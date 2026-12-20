"""Stores price snapshots as JSONL (one JSON object per line).

Each line represents one fetch. Price history charts will read from this file
later, so the raw fields are kept without loss.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .albion import PriceRecord

DEFAULT_DATA_DIR = "data"
HISTORY_FILENAME = "history.jsonl"


def save_snapshot(
    records: Sequence[PriceRecord],
    server: str,
    quality: int,
    data_dir: str | Path = DEFAULT_DATA_DIR,
    now: datetime | None = None,
) -> Path:
    """Appends one fetch to the history.jsonl file as a single line."""
    moment = now if now is not None else datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "fetched_at": moment.isoformat(timespec="seconds"),
        "server": server,
        "quality": quality,
        "records": [record.to_dict() for record in records],
    }
    directory = Path(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    file_path = directory / HISTORY_FILENAME
    with file_path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return file_path


def load_snapshots(data_dir: str | Path = DEFAULT_DATA_DIR) -> list[dict[str, Any]]:
    """Reads every saved snapshot; returns an empty list if the file is missing."""
    file_path = Path(data_dir) / HISTORY_FILENAME
    if not file_path.exists():
        return []
    snapshots: list[dict[str, Any]] = []
    with file_path.open("r", encoding="utf-8") as stream:
        for line in stream:
            line = line.strip()
            if not line:
                continue
            snapshots.append(json.loads(line))
    return snapshots
