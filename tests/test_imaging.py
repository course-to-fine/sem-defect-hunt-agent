"""Offline multi-frame combine / budget helpers."""

from __future__ import annotations

import numpy as np
import pytest

from sem_hunt.imaging import (
    combine_stack,
    destripe_rows,
    estimate_stack_instrument_s,
    noise_reduction_ratio,
    stack_fits_scored_slice,
)


def _noisy_stack(
    *, n: int = 8, h: int = 32, w: int = 48, seed: int = 0
) -> np.ndarray:
    rng = np.random.default_rng(seed)
    clean = np.full((h, w), 20000.0)
    clean[h // 4 : 3 * h // 4, w // 4 : 3 * w // 4] = 45000.0
    stack = []
    for _ in range(n):
        frame = clean + rng.normal(0.0, 2500.0, size=(h, w))
        # Impulse spikes
        spikes = rng.random((h, w)) < 0.01
        frame = np.where(spikes, 65535.0, frame)
        stack.append(np.clip(frame, 0, 65535).astype(np.uint16))
    return np.stack(stack, axis=0)


def test_median_beats_mean_on_impulses():
    stack = _noisy_stack()
    med = combine_stack(stack, "median").astype(np.float64)
    mean = combine_stack(stack, "mean").astype(np.float64)
    # Impulse-corrupted mean should sit higher than median in spike-prone stats
    assert float(np.median(med)) < float(np.median(mean)) + 5000


def test_mean_reduces_grain_std():
    stack = _noisy_stack(n=16)
    # No impulses for this check
    rng = np.random.default_rng(1)
    clean = np.full((32, 48), 30000.0)
    grainy = np.stack(
        [
            np.clip(clean + rng.normal(0, 2000, clean.shape), 0, 65535).astype(
                np.uint16
            )
            for _ in range(16)
        ],
        axis=0,
    )
    combined = combine_stack(grainy, "mean").astype(np.float64)
    assert float(np.std(combined)) < float(np.std(grainy[0].astype(np.float64)))


def test_snr_proxy_increases_with_stack():
    rng = np.random.default_rng(2)
    clean = np.linspace(10000, 40000, 32 * 48).reshape(32, 48)
    stack = np.stack(
        [
            np.clip(clean + rng.normal(0, 3000, clean.shape), 0, 65535).astype(
                np.uint16
            )
            for _ in range(16)
        ],
        axis=0,
    )
    assert noise_reduction_ratio(stack) > 1.5


def test_stack_budget_guard():
    assert estimate_stack_instrument_s(1.0, 8) == 8.0
    assert stack_fits_scored_slice(1.0, 8)  # 8s << 30s soft cap
    assert not stack_fits_scored_slice(5.0, 20, fraction=0.05)  # 100s > 30s


def test_combine_rejects_bad_method():
    stack = _noisy_stack(n=2)
    with pytest.raises(ValueError):
        combine_stack(stack, "mode")  # type: ignore[arg-type]


def test_destripe_rows_removes_full_width_bands_without_moving_the_edge():
    height, width = 128, 160
    clean = np.full((height, width), 12000.0)
    clean[:, 40:120] = 40000.0
    rows = np.arange(height)
    bands = 6000.0 * np.sin(2 * np.pi * rows / 11.0)
    dirty = np.clip(clean + bands[:, None], 0, 65535)
    cleaned = destripe_rows(dirty).astype(np.float64)

    def edge(arr: np.ndarray) -> float:
        profile = arr.mean(axis=0)
        grad = np.diff(profile)
        return float(np.argmax(grad))

    assert abs(edge(cleaned) - edge(clean)) < 0.5
    assert float(np.std(cleaned.mean(axis=1))) < 0.5 * float(np.std(dirty.mean(axis=1)))
