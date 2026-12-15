"""SemSession protocol — instrument surface shared by FakeSEM and semtwin."""

from __future__ import annotations

from typing import Any, Mapping, Protocol, runtime_checkable

import numpy as np


@runtime_checkable
class SemSession(Protocol):
    """Minimal SEM control surface used by focus, policy, and agent."""

    @property
    def actions_used(self) -> int: ...

    @property
    def time_s_used(self) -> float: ...

    def set(self, **controls: float) -> None:
        """Set instrument controls (SI units)."""

    def wait(self, seconds: float) -> None:
        """Advance simulated clock."""

    def act(self, name: str) -> None:
        """Fire a named action (e.g. autoFocus)."""

    def acquire(self) -> tuple[np.ndarray, Mapping[str, float]]:
        """Grab image + readouts; returns (uint16 HxW, readout dict)."""

    def submit(self, **answer: float) -> Mapping[str, Any]:
        """Submit locate (x, y) or measure (value) answer."""

    def close(self) -> None:
        """Release the session."""
