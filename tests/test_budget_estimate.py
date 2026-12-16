"""Unit costs and reconcile against live sandbox baselines."""

from __future__ import annotations

import pytest

from sem_hunt.budget_estimate import (
    DEFAULT_UNIT_COSTS,
    Estimate,
    autofocus_count,
    estimate_campaign,
    estimate_extent,
    estimate_mosaic,
    exceeds_operator_caps,
    format_estimate_report,
    reconcile,
)


def test_autofocus_count():
    assert autofocus_count(0, 4) == 0
    assert autofocus_count(64, 4) == 16
    assert autofocus_count(5, 4) == 2
    assert autofocus_count(3, 1) == 3


def test_estimate_vision_hunt_under_practice():
    from sem_hunt.budget_estimate import estimate_vision_hunt

    est = estimate_vision_hunt(grid_half=1, stack_frames=2)
    d = est.as_dict()
    assert est.kind == "vision_hunt"
    assert d["vs_practice"]["actions_frac"] < 0.2
    assert est.assumptions["n_cells"] == 9


def test_extent_baseline_49_tiles():
    est = estimate_extent(n_tiles=49, frames=1)
    assert est.actions == 50
    assert est.n_tiles == 49
    assert est.instrument_s == pytest.approx(63.7, rel=1e-6)
    assert est.as_dict()["vs_practice"]["actions_frac"] == pytest.approx(50 / 420)


def test_extent_from_half_cells():
    est = estimate_extent(half_cells=3)
    assert est.n_tiles == 49
    assert est.actions == 50


def test_mosaic_baseline_64_af4():
    est = estimate_mosaic(n_tiles=64, frames=2, autofocus_every=4)
    assert est.actions == 208
    assert est.n_tiles == 64
    assert est.instrument_s == pytest.approx(268.014977, rel=1e-6)
    assert est.assumptions["autofocus_count"] == 16
    assert est.assumptions["sets_per_tile"] == 3


def test_mosaic_coalesce_sets():
    est = estimate_mosaic(
        n_tiles=64, frames=2, autofocus_every=4, coalesce_sets=True
    )
    assert est.actions == 64 + 16  # 1 set/tile + AF
    assert est.assumptions["sets_per_tile"] == 1


def test_campaign_sums():
    camp = estimate_campaign(
        specimens=["soimems"],
        n_presets=3,
        half_cells=3,
        mosaic_n_tiles=64,
        autofocus_every=4,
    )
    assert camp.actions == 50 + 3 * 208
    assert camp.instrument_s == pytest.approx(63.7 + 3 * 268.014977, rel=1e-6)
    assert len(camp.runs) == 4


def test_reconcile_perfect_hit():
    est = estimate_mosaic(n_tiles=64, frames=2, autofocus_every=4)
    r = reconcile(est, actual_actions=208, actual_instrument_s=est.instrument_s)
    assert r.delta_actions == 0
    assert r.delta_instrument_s == pytest.approx(0.0)
    assert r.pct_error_actions == pytest.approx(0.0)
    assert r.pct_error_instrument_s == pytest.approx(0.0)


def test_reconcile_overrun():
    est = Estimate(
        kind="extent",
        actions=50,
        instrument_s=63.7,
        n_tiles=49,
    )
    r = reconcile(est, actual_actions=60, actual_instrument_s=70.0)
    assert r.delta_actions == 10
    assert r.delta_instrument_s == pytest.approx(6.3)
    assert r.pct_error_actions == pytest.approx(20.0)


def test_reconcile_from_dict():
    r = reconcile(
        {"actions": 100, "instrument_s": 200.0},
        actual_actions=90,
        actual_instrument_s=180.0,
    )
    assert r.delta_actions == -10
    assert r.pct_error_actions == pytest.approx(-10.0)


def test_exceeds_operator_caps():
    est = estimate_mosaic(n_tiles=64, frames=2, autofocus_every=4)
    warns = exceeds_operator_caps(est, max_instrument_s=100.0, max_tiles=40)
    assert any("max_instrument_s" in w for w in warns)
    assert any("max_tiles" in w for w in warns)
    assert exceeds_operator_caps(est, max_instrument_s=1800.0, max_tiles=80) == []


def test_format_estimate_report_contains_envelopes():
    text = format_estimate_report(estimate_extent(n_tiles=49))
    assert "actions=50" in text
    assert "vs practice" in text
    assert "vs scored" in text


def test_unit_costs_defaults_match_measurement():
    assert DEFAULT_UNIT_COSTS.extent_instrument_s_per_tile == pytest.approx(
        63.7 / 49
    )
    assert DEFAULT_UNIT_COSTS.mosaic_instrument_s_per_frame == pytest.approx(
        268.014977 / 64 / 2
    )
    assert DEFAULT_UNIT_COSTS.mosaic_sets_per_tile == 3
