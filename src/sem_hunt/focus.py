"""Focus module protocol + stub (real AF later)."""

from __future__ import annotations

from typing import Protocol

from sem_hunt.session import SemSession
from sem_hunt.trace import TraceLogger


class FocusModule(Protocol):
    def run(self, session: SemSession) -> None:
        """Bring the column into usable focus (may use actions)."""


class NullFocus:
    """No-op focus stub for dry-run scaffolding."""

    def __init__(self, logger: TraceLogger | None = None) -> None:
        self._log = logger

    def run(self, session: SemSession) -> None:
        if self._log is not None:
            self._log.event(
                "focus",
                {"module": "NullFocus"},
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )


class AutoFocusStub:
    """Attempts ``act('autoFocus')`` once; falls back to no-op on failure."""

    def __init__(self, logger: TraceLogger | None = None) -> None:
        self._log = logger

    def run(self, session: SemSession) -> None:
        try:
            session.act("autoFocus")
            payload: dict = {"module": "AutoFocusStub", "ok": True}
        except Exception as exc:  # noqa: BLE001 — stub must not abort hunt
            payload = {"module": "AutoFocusStub", "ok": False, "error": str(exc)}
        if self._log is not None:
            self._log.event(
                "focus",
                payload,
                actions_used=session.actions_used,
                time_s_used=session.time_s_used,
            )
