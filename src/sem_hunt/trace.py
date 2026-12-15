"""Append-only JSONL action logger."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from sem_hunt.types import TraceEvent


class TraceLogger:
    def __init__(
        self,
        path: Path | str | None = None,
        *,
        also_stdout: bool = True,
        stream: TextIO | None = None,
    ) -> None:
        self._path = Path(path) if path else None
        self._also_stdout = also_stdout
        self._stream = stream or sys.stdout
        self.events: list[TraceEvent] = []
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            # truncate on open
            self._path.write_text("", encoding="utf-8")

    def event(
        self,
        kind: str,
        payload: dict[str, Any] | None = None,
        *,
        actions_used: int = 0,
        time_s_used: float = 0.0,
    ) -> TraceEvent:
        ev = TraceEvent(
            kind=kind,
            payload=payload or {},
            actions_used=actions_used,
            time_s_used=time_s_used,
        )
        self.events.append(ev)
        line = json.dumps(ev.to_dict(), default=str)
        if self._path is not None:
            with self._path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        if self._also_stdout:
            print(f"[trace] {line}", file=self._stream)
        return ev
