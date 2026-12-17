"""Multi-frame SEM capture and noise reduction (numpy-only).

Beam / scan noise on a single frame is expected. For a static scene the usual
fix is to average several full frames. Prefer **median** when impulse
(salt-and-pepper) spikes dominate; **mean** when the noise is closer to
stationary shot noise.

Instrument time scales roughly as ``n_frames * frameTime`` (each
``acquire`` waits one frame). Scoring wall-clock is only **600 s** — keep
stacks short and reserve time for search / focus / submit.

Decision honesty (bias, alternatives, stated rule): 
``docs/research/decision-cards/DC-001-frame-denoise.md``.
Hunt-loop preference: ROI / reduced-area stacks after coarse localize;
do not treat uncalibrated spatial/ML denoise as measure-task truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Mapping, Protocol, Sequence

import numpy as np

from sem_hunt.budget import SCORED_BUDGET

CombineMethod = Literal["mean", "median"]

# Soft cap: multi-frame denoise should stay a small slice of the scored-challenge clock.
DEFAULT_STACK_BUDGET_FRACTION = 0.05  # 5% of 600 s ≈ 30 s


class _AcquireSession(Protocol):
    def acquire(self) -> tuple[np.ndarray, Mapping[str, float]]: ...


@dataclass(frozen=True)
class StackResult:
    frames: np.ndarray
    """Stacked frames, shape ``(n, H, W)``, dtype float64 working copy source."""

    combined: np.ndarray
    """Denoised frame as ``uint16``."""

    method: CombineMethod
    frame_time_s: float
    estimated_instrument_s: float
    readouts: Mapping[str, float]
    """Readouts from the last acquire."""


def estimate_stack_instrument_s(frame_time_s: float, n_frames: int) -> float:
    """Rough instrument-time cost of ``n_frames`` full-frame acquires."""
    if n_frames < 1:
        raise ValueError("n_frames must be >= 1")
    return float(frame_time_s) * int(n_frames)


def stack_fits_scored_slice(
    frame_time_s: float,
    n_frames: int,
    *,
    budget_time_s: float = SCORED_BUDGET.time_s,
    fraction: float = DEFAULT_STACK_BUDGET_FRACTION,
) -> bool:
    """True if estimated stack cost is within ``fraction`` of the scored-run clock."""
    return estimate_stack_instrument_s(frame_time_s, n_frames) <= budget_time_s * fraction


def combine_stack(
    frames: np.ndarray | Sequence[np.ndarray],
    method: CombineMethod = "median",
) -> np.ndarray:
    """Reduce a stack to one ``uint16`` frame.

    ``median`` resists bright impulse spikes; ``mean`` maximises SNR for
    roughly Gaussian / Poisson grain on a static specimen.
    """
    stack = _as_stack(frames)
    if method == "mean":
        reduced = np.mean(stack, axis=0)
    elif method == "median":
        reduced = np.median(stack, axis=0)
    else:
        raise ValueError(f"unknown combine method: {method!r}")
    return np.clip(np.rint(reduced), 0, 65535).astype(np.uint16)


def destripe_rows(
    image: np.ndarray,
    *,
    margin_frac: float = 0.08,
    band_rows: int = 31,
) -> np.ndarray:
    """Remove full-width row bands using the side margins.

    On the rejected measure frames the same bright rows ran through the film
    and the square, and a 3-frame median left them in place. The offset kept
    here is only the fast part of the margin level, so a slow vertical ramp
    stays. A value added to a whole row does not move a vertical edge.
    """
    arr = np.asarray(image, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] < 16 or arr.shape[0] < 3:
        return np.clip(np.rint(arr), 0, 65535).astype(np.uint16)
    width = int(arr.shape[1])
    margin = max(8, int(round(width * float(margin_frac))))
    if margin * 2 >= width:
        margin = max(1, width // 8)
    offset = np.median(
        np.concatenate([arr[:, :margin], arr[:, -margin:]], axis=1),
        axis=1,
    )
    kernel = int(band_rows)
    if kernel % 2 == 0:
        kernel += 1
    if offset.size >= kernel and kernel >= 3:
        smooth = np.convolve(offset, np.ones(kernel) / kernel, mode="same")
        offset = offset - smooth
    else:
        offset = offset - np.median(offset)
    cleaned = arr - offset[:, None]
    return np.clip(np.rint(cleaned), 0, 65535).astype(np.uint16)


def acquire_stack(
    session: _AcquireSession,
    n_frames: int,
    *,
    method: CombineMethod = "median",
    frame_time_hint_s: float | None = None,
    max_instrument_s: float | None = None,
) -> StackResult:
    """Acquire ``n_frames`` and combine. Does not start a challenge.

    If ``max_instrument_s`` is set, raises ``RuntimeError`` before acquiring
    when ``n_frames * frame_time_hint`` would exceed that cap.
    """
    if n_frames < 1:
        raise ValueError("n_frames must be >= 1")

    hint = float(frame_time_hint_s) if frame_time_hint_s is not None else 1.0
    estimated = estimate_stack_instrument_s(hint, n_frames)
    if max_instrument_s is not None and estimated > max_instrument_s:
        raise RuntimeError(
            f"stack too costly: ~{estimated:.2f}s > max {max_instrument_s:.2f}s "
            f"({n_frames} × {hint:.3f}s frameTime)"
        )

    frames: list[np.ndarray] = []
    readouts: Mapping[str, float] = {}
    measured_ft = hint
    for _ in range(n_frames):
        image, readouts = session.acquire()
        frames.append(np.asarray(image))
        measured_ft = float(readouts.get("frameTime", measured_ft) or measured_ft)

    stack = np.stack(frames, axis=0)
    combined = combine_stack(stack, method=method)
    return StackResult(
        frames=stack,
        combined=combined,
        method=method,
        frame_time_s=measured_ft,
        estimated_instrument_s=estimate_stack_instrument_s(measured_ft, n_frames),
        readouts=dict(readouts),
    )


def save_png16(path: Path | str, image: Any) -> Path:
    """Write a 16-bit grayscale PNG. Creates parent directories as needed."""
    from PIL import Image

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(image)
    if arr.dtype != np.uint16:
        arr = np.clip(np.rint(arr), 0, 65535).astype(np.uint16)
    Image.fromarray(arr).save(out)
    return out


def highpass_std(image: np.ndarray) -> float:
    """Local grain estimate: std of image minus 3×3 box mean (structure suppressed)."""
    img = np.asarray(image, dtype=np.float64)
    # Pad-reflect 3×3 mean without SciPy.
    p = np.pad(img, 1, mode="edge")
    acc = (
        p[0:-2, 0:-2]
        + p[0:-2, 1:-1]
        + p[0:-2, 2:]
        + p[1:-1, 0:-2]
        + p[1:-1, 1:-1]
        + p[1:-1, 2:]
        + p[2:, 0:-2]
        + p[2:, 1:-1]
        + p[2:, 2:]
    ) / 9.0
    return float(np.std(img - acc))


def noise_reduction_ratio(frames: np.ndarray | Sequence[np.ndarray]) -> float:
    """SNR-gain proxy: highpass_std(single) / highpass_std(mean). Higher is better."""
    stack = _as_stack(frames)
    if stack.shape[0] < 2:
        return 1.0
    single = highpass_std(stack[0])
    stacked = highpass_std(np.mean(stack, axis=0))
    if stacked <= 0:
        return float("inf")
    return single / stacked


def _as_stack(frames: np.ndarray | Sequence[np.ndarray]) -> np.ndarray:
    if isinstance(frames, np.ndarray) and frames.ndim == 3:
        stack = frames
    else:
        stack = np.stack([np.asarray(f) for f in frames], axis=0)
    if stack.ndim != 3:
        raise ValueError(f"expected stack (n,H,W); got shape {stack.shape}")
    if stack.shape[0] < 1:
        raise ValueError("empty frame stack")
    return stack.astype(np.float64, copy=False)
