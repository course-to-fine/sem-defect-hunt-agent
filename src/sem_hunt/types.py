"""Shared dataclasses for observations, answers, and action traces."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping

import numpy as np


@dataclass
class Observation:
    image: np.ndarray
    readouts: Mapping[str, float]


@dataclass(frozen=True)
class Answer:
    """Locate uses x/y; measure uses value."""

    x: float | None = None
    y: float | None = None
    value: float | None = None

    def as_kwargs(self) -> dict[str, float]:
        out: dict[str, float] = {}
        if self.x is not None:
            out["x"] = self.x
        if self.y is not None:
            out["y"] = self.y
        if self.value is not None:
            out["value"] = self.value
        return out


@dataclass
class TraceEvent:
    kind: str
    payload: dict[str, Any] = field(default_factory=dict)
    actions_used: int = 0
    time_s_used: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
