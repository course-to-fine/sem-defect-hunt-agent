"""Pose recovery for sandbox adversity: untilt, zero rot/srot, focus=wd.

Autos stay off — no ``autoFocus`` / other locked ``auto*``. Optional
``beamShiftReset`` when the session schema exposes that action.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from sem_hunt.geometry import pose_is_untilted, read_pose_angles


class _RecoverSession(Protocol):
    def set(self, **controls: Any) -> None: ...

    def act(self, name: str) -> None: ...

    def get_controls(self) -> Mapping[str, Any]: ...


@dataclass(frozen=True)
class RecoveryResult:
    controls_set: dict[str, Any]
    beam_shift_reset: bool
    untilted: bool
    tilt: float
    rot: float
    srot: float
    focus: float | None
    wd: float | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "controls_set": dict(self.controls_set),
            "beam_shift_reset": self.beam_shift_reset,
            "untilted": self.untilted,
            "tilt": self.tilt,
            "rot": self.rot,
            "srot": self.srot,
            "focus": self.focus,
            "wd": self.wd,
        }


def _read_wd_focus(controls: Mapping[str, Any]) -> tuple[float | None, float | None]:
    wd_raw = controls.get("wd")
    focus_raw = controls.get("focus")
    wd = float(wd_raw) if wd_raw is not None else None
    focus = float(focus_raw) if focus_raw is not None else None
    return wd, focus


def recover_pose(
    session: _RecoverSession,
    *,
    beam_shift_reset: bool = True,
    schema: Mapping[str, Any] | None = None,
) -> RecoveryResult:
    """Batched untilt / zero rot·srot / focus=wd (one write).

    Does not call ``autoFocus``. If ``wd`` is missing, leaves ``focus`` unchanged.
    """
    before: Mapping[str, Any] = {}
    getter = getattr(session, "get_controls", None)
    if callable(getter):
        try:
            before = dict(getter())
        except Exception:  # noqa: BLE001
            before = {}

    wd, _focus_before = _read_wd_focus(before)
    controls: dict[str, Any] = {
        "tilt": 0.0,
        "rot": 0.0,
        "srot": 0.0,
        "stigX": 0.0,
        "stigY": 0.0,
    }
    if wd is not None:
        controls["focus"] = wd
    elif before.get("focus") is not None:
        # No wd readout — keep focus as-is rather than inventing a WD.
        pass

    session.set(**controls)

    did_bsr = False
    if beam_shift_reset and _action_allowed(schema, "beamShiftReset"):
        try:
            session.act("beamShiftReset")
            did_bsr = True
        except Exception:  # noqa: BLE001 — optional
            did_bsr = False

    after: Mapping[str, Any] = controls
    if callable(getter):
        try:
            after = dict(getter())
        except Exception:  # noqa: BLE001
            after = {**before, **controls}

    tilt, rot, srot = read_pose_angles(after)
    wd_a, focus_a = _read_wd_focus(after)
    return RecoveryResult(
        controls_set=dict(controls),
        beam_shift_reset=did_bsr,
        untilted=pose_is_untilted(after),
        tilt=tilt,
        rot=rot,
        srot=srot,
        focus=focus_a,
        wd=wd_a,
    )


def _action_allowed(schema: Mapping[str, Any] | None, name: str) -> bool:
    if schema is None:
        # Sandbox usually has beamShiftReset; try unless schema says otherwise.
        return True
    actions = schema.get("actions")
    if actions is None:
        return True
    if isinstance(actions, Mapping):
        return name in actions
    if isinstance(actions, (list, tuple, set)):
        return name in actions
    return True
