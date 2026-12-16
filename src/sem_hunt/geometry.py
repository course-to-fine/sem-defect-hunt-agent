"""Untilted FOV pixel ↔ stage geometry (instrument-usage-guide §2.4).

Refuse conversions when tilt / rot / srot are not near zero — the twin
centring formulas assume an untilted, unscanned-rotated field.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

# Radians: recovery targets exact 0; allow tiny float noise.
DEFAULT_POSE_EPS_RAD = 1.0e-4


@dataclass(frozen=True)
class PoseGuardError(RuntimeError):
    """Raised when pixel→stage is requested with non-zero tilt/rot/srot."""

    message: str
    tilt: float
    rot: float
    srot: float

    def __str__(self) -> str:  # noqa: D105
        return self.message


def pixel_to_stage(
    u: float,
    v: float,
    *,
    stage_x: float,
    stage_y: float,
    pixel: float,
    width: int,
    height: int,
) -> tuple[float, float]:
    """Twin geometry: image left/top ↔ +stage X/Y (§2.4)."""
    cx, cy = width / 2.0, height / 2.0
    return stage_x - (u - cx) * pixel, stage_y - (v - cy) * pixel


def stage_delta_to_centre(
    u: float,
    v: float,
    *,
    pixel: float,
    width: int,
    height: int,
) -> tuple[float, float]:
    """Δstage to bring pixel (u,v) to image centre (untilted)."""
    cx, cy = width / 2.0, height / 2.0
    return -(u - cx) * pixel, -(v - cy) * pixel


def read_pose_angles(controls_or_readouts: Mapping[str, Any]) -> tuple[float, float, float]:
    """Return (tilt, rot, srot) in radians from controls or readouts."""
    tilt = float(controls_or_readouts.get("tilt", 0.0) or 0.0)
    rot = float(
        controls_or_readouts.get("rot")
        if controls_or_readouts.get("rot") is not None
        else controls_or_readouts.get("rotation", 0.0)
        or 0.0
    )
    srot = float(controls_or_readouts.get("srot", 0.0) or 0.0)
    return tilt, rot, srot


def pose_is_untilted(
    controls_or_readouts: Mapping[str, Any],
    *,
    eps_rad: float = DEFAULT_POSE_EPS_RAD,
) -> bool:
    tilt, rot, srot = read_pose_angles(controls_or_readouts)
    return abs(tilt) <= eps_rad and abs(rot) <= eps_rad and abs(srot) <= eps_rad


def assert_untilted_for_geometry(
    controls_or_readouts: Mapping[str, Any],
    *,
    eps_rad: float = DEFAULT_POSE_EPS_RAD,
) -> None:
    """Raise ``PoseGuardError`` if tilt/rot/srot exceed ``eps_rad``."""
    tilt, rot, srot = read_pose_angles(controls_or_readouts)
    if abs(tilt) > eps_rad or abs(rot) > eps_rad or abs(srot) > eps_rad:
        raise PoseGuardError(
            message=(
                "pixel→stage refused: FOV not untilted "
                f"(tilt={tilt:.6g}, rot={rot:.6g}, srot={srot:.6g}); "
                "run recovery first"
            ),
            tilt=tilt,
            rot=rot,
            srot=srot,
        )


def hit_to_stage(
    u: float,
    v: float,
    *,
    stage_x: float,
    stage_y: float,
    pixel: float,
    width: int,
    height: int,
    pose: Mapping[str, Any] | None = None,
    eps_rad: float = DEFAULT_POSE_EPS_RAD,
) -> dict[str, float]:
    """Convert a pixel hit to stage metres; optionally enforce untilted pose.

    Returns a trace-friendly dict with inputs and outputs.
    """
    if pose is not None:
        assert_untilted_for_geometry(pose, eps_rad=eps_rad)
    sx, sy = pixel_to_stage(
        u,
        v,
        stage_x=stage_x,
        stage_y=stage_y,
        pixel=pixel,
        width=width,
        height=height,
    )
    return {
        "u": float(u),
        "v": float(v),
        "pixel": float(pixel),
        "width": float(width),
        "height": float(height),
        "stage_x0": float(stage_x),
        "stage_y0": float(stage_y),
        "stage_x": float(sx),
        "stage_y": float(sy),
    }
