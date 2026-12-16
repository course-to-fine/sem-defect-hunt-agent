"""Win rule for the false-color locate probe (no API)."""

from __future__ import annotations

from sem_hunt.vision_fusion_probe import score_fusion_rows


def _row(trial: str, role: str, etd, dual, fused) -> dict:
    def arm(points):
        return {"kept": [{"u": u, "v": v} for u, v in points]}

    return {
        "trial": trial,
        "role": role,
        "arms": {
            "etd": arm(etd),
            "dual_png": arm(dual),
            "falsecolor": arm(fused),
        },
    }


def test_fusion_wins_only_when_it_beats_both_controls():
    rows = [
        _row("a0", "anchor", [(10, 10)], [(10, 12)], [(12, 11)]),
        _row("a1", "anchor", [(400, 200)], [], [(420, 210)]),
        _row("g", "gain", [], [], [(50, 60)]),
    ]
    scored = score_fusion_rows(rows, match_px=80)
    assert scored["win"] is True
    assert scored["reasons"] == []


def test_fusion_tie_with_dual_png_is_not_a_win():
    rows = [
        _row("a0", "anchor", [(10, 10)], [], [(11, 10)]),
        _row("g", "gain", [], [(50, 60)], [(51, 60)]),
    ]
    scored = score_fusion_rows(rows)
    assert scored["win"] is False
    assert any("dual-PNG" in reason for reason in scored["reasons"])


def test_anchor_regression_is_not_a_win():
    rows = [
        _row("a0", "anchor", [(10, 10)], [], [(400, 400)]),
        _row("g", "gain", [], [], [(20, 20)]),
    ]
    scored = score_fusion_rows(rows, match_px=80)
    assert scored["win"] is False
    assert any("farther than" in reason for reason in scored["reasons"])


def test_gain_miss_is_not_a_win():
    rows = [
        _row("a0", "anchor", [(10, 10)], [], [(12, 10)]),
        _row("g", "gain", [], [], []),
    ]
    scored = score_fusion_rows(rows)
    assert scored["win"] is False
    assert any("gain frame" in reason for reason in scored["reasons"])
