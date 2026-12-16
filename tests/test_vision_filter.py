"""Geometry reject / physical-size ranking for locate hits."""

from __future__ import annotations

from sem_hunt.vision_filter import (
    allowlist_for_task,
    cluster_consensus,
    filter_geometry_hits,
    filter_identity_hits,
    hit_rank_physical,
    is_elongated_noncompact,
    is_geometry_hit,
    is_singleton_large,
    physical_size_m,
)


def test_geometry_corner_rejected():
    hit = {
        "label": "feature",
        "note": "Bright pad corner with L-junction",
        "confidence": 0.9,
        "radius_px": 40.0,
    }
    assert is_geometry_hit(hit) is True
    assert filter_geometry_hits([hit]) == []


def test_particle_kept():
    hit = {
        "label": "loose particle",
        "note": "Compact oval bead on the surface",
        "confidence": 0.8,
        "radius_px": 20.0,
    }
    assert is_geometry_hit(hit) is False
    kept = filter_geometry_hits([hit])
    assert len(kept) == 1


def test_particle_on_pad_without_compact_rejected():
    hit = {
        "label": "loose particle",
        "note": "Bright particle sitting on the pad near a track",
        "confidence": 0.9,
        "radius_px": 18.0,
    }
    assert is_geometry_hit(hit) is True
    assert filter_geometry_hits([hit]) == []


def test_compact_bead_near_pad_kept():
    hit = {
        "label": "loose particle",
        "note": "Compact oval bead near a pad, away from edges",
        "confidence": 0.85,
        "radius_px": 20.0,
    }
    assert is_geometry_hit(hit) is False
    assert len(filter_geometry_hits([hit])) == 1


def test_compact_on_corner_rejected():
    hit = {
        "label": "loose particle",
        "note": "Compact bead on the die corner",
        "confidence": 0.9,
        "radius_px": 22.0,
    }
    assert is_geometry_hit(hit) is True
    assert filter_geometry_hits([hit]) == []


def test_compact_bead_at_frame_edge_kept():
    """seed80 trial-001: 'edge of the frame' must not count as die edge."""
    hit = {
        "label": "loose particle",
        "note": (
            "Bright rounded bead with shaded interior at the left edge of the "
            "frame, sitting on the patterned region above the comb fingers. "
            "It is partly cut off by the image border."
        ),
        "confidence": 0.7,
        "radius_px": 42.0,
    }
    assert is_geometry_hit(hit) is False
    assert len(filter_geometry_hits([hit])) == 1


def test_compact_bead_near_top_edge_kept():
    hit = {
        "label": "bead",
        "note": "Largest compact round bright bead, near the top edge on bare die next to a pad.",
        "confidence": 0.5,
        "radius_px": 12.0,
    }
    assert is_geometry_hit(hit) is False
    assert len(filter_geometry_hits([hit])) == 1


def test_track_edge_junction_still_rejected():
    hit = {
        "label": "loose particle",
        "note": (
            "Bright compact round bead with a bright rim, sitting at the "
            "junction of a horizontal track edge and a vertical line."
        ),
        "confidence": 0.9,
        "radius_px": 33.0,
    }
    assert is_geometry_hit(hit) is True
    assert filter_geometry_hits([hit]) == []


def test_elongated_diagonal_comb_rejected():
    """seed80 trial-000: FOV-spanning comb mislabel must not beat compact beads."""
    hit = {
        "label": "elongated debris/fiber",
        "note": (
            "Large diagonal textured foreign body lying across the die from "
            "lower-left to upper-right. It is the largest foreign object but "
            "is elongated rather than compact."
        ),
        "confidence": 0.4,
        "radius_px": 45.0,
    }
    assert is_elongated_noncompact(hit) is True
    assert filter_geometry_hits([hit]) == []


def test_finger_tip_fp_rejected():
    """a9b: large blob at bottom of vertical finger-like lines must not slew."""
    from sem_hunt.vision_filter import is_finger_tip_fp

    hit = {
        "label": "loose particle",
        "note": (
            "Largest compact bright textured blob, at the bottom of the "
            "vertical finger-like lines inside the raised region."
        ),
        "confidence": 0.35,
        "radius_px": 55.0,
    }
    assert is_finger_tip_fp(hit) is True
    assert filter_geometry_hits([hit]) == []


def test_compact_bead_away_from_fingers_kept():
    from sem_hunt.vision_filter import is_finger_tip_fp

    hit = {
        "label": "loose particle",
        "note": (
            "Small bright compact blob inside the upper-right die region, "
            "away from the rectilinear borders and comb fingers."
        ),
        "confidence": 0.35,
        "radius_px": 4.0,
    }
    assert is_finger_tip_fp(hit) is False
    assert len(filter_geometry_hits([hit])) == 1


def test_empty_note_allowed():
    hit = {"label": "x", "note": "", "confidence": 0.5, "radius_px": 10.0}
    assert is_geometry_hit(hit) is False
    assert len(filter_geometry_hits([hit])) == 1


def test_physical_size_rank():
    small = {"radius_px": 5.0, "pixel": 1e-7, "confidence": 0.99}
    large = {"radius_px": 20.0, "pixel": 1e-7, "confidence": 0.4}
    assert physical_size_m(large) > physical_size_m(small)
    assert hit_rank_physical(large) > hit_rank_physical(small)


def test_singleton_large_min_conf_floor():
    """a12: conf 0.3 must not slew alone; conf 0.45 still can."""
    low = {"radius_px": 28.0, "pixel": 1e-6, "confidence": 0.3}
    assert is_singleton_large(low, min_conf=0.45) is False
    ok = {"radius_px": 28.0, "pixel": 1e-6, "confidence": 0.45}
    assert is_singleton_large(ok, min_conf=0.45) is True


def test_singleton_large_by_radius_px():
    hit = {"radius_px": 14.0, "pixel": 1e-7, "confidence": 0.4}
    assert is_singleton_large(hit) is True
    dust = {"radius_px": 3.0, "pixel": 1e-7, "confidence": 0.9}
    assert is_singleton_large(dust) is False
    low_conf = {"radius_px": 20.0, "pixel": 1e-7, "confidence": 0.2}
    assert is_singleton_large(low_conf) is False


def test_singleton_large_by_physical_m():
    # Need radius_px ≥ 8 plus physical ≥2 µm
    hit = {"radius_px": 8.0, "pixel": 3e-7, "confidence": 0.5}
    assert physical_size_m(hit) >= 2e-6
    assert is_singleton_large(hit) is True
    tiny = {"radius_px": 3.0, "pixel": 5e-7, "confidence": 0.5}
    assert is_singleton_large(tiny) is False
    # a8 regression: low-mag dust with large physical_m must not slew
    dust_low_mag = {"radius_px": 4.5, "pixel": 1.24e-6, "confidence": 0.4}
    assert physical_size_m(dust_low_mag) >= 2e-6
    assert is_singleton_large(dust_low_mag) is False


def test_unique_largest_ratio():
    from sem_hunt.vision_filter import is_unique_largest

    big = {"radius_px": 20.0, "pixel": 1e-7, "confidence": 0.6}
    small = {"radius_px": 10.0, "pixel": 1e-7, "confidence": 0.6}
    assert is_unique_largest([big, small], big, size_ratio=1.5) is True
    close = {"radius_px": 18.0, "pixel": 1e-7, "confidence": 0.6}
    assert is_unique_largest([big, close], big, size_ratio=1.5) is False


def test_cluster_consensus():
    a = {"stage_x": 1e-4, "stage_y": 2e-4, "radius_px": 10.0, "pixel": 1e-7, "confidence": 0.7}
    b = {"stage_x": 1.002e-4, "stage_y": 2.001e-4, "radius_px": 8.0, "pixel": 1e-7, "confidence": 0.6}
    c = {"stage_x": 5e-4, "stage_y": 5e-4, "radius_px": 30.0, "pixel": 1e-7, "confidence": 0.5}
    best, strong, cluster = cluster_consensus([a, b, c], consensus_um=5.0)
    assert best is not None
    # a and b agree; the larger lone hit c does not outrank that pair.
    assert strong is True
    assert len(cluster) == 2
    assert best["stage_x"] == a["stage_x"]
    best2, strong2, cluster2 = cluster_consensus([a, b], consensus_um=5.0)
    assert strong2 is True
    assert len(cluster2) == 2
    assert best2["stage_x"] == a["stage_x"]
    alone, weak, solo = cluster_consensus([c, a], consensus_um=5.0)
    assert weak is False
    assert len(solo) == 1
    assert alone["radius_px"] == 30.0


def _square_hit(
    stage_x: float,
    stage_y: float,
    radius_px: float,
    confidence: float,
    pixel: float,
) -> dict[str, float | str | bool]:
    return {
        "stage_x": stage_x,
        "stage_y": stage_y,
        "radius_px": radius_px,
        "confidence": confidence,
        "pixel": pixel,
        "object_class": "geometry",
        "morphology": "unknown",
        "keep": True,
        "label": "unetched square",
    }


def test_unetched_coarse_cap_keeps_the_agreeing_square():
    """Frame-filling guesses lose to the 48 px pair from the metalens trial."""
    from sem_hunt.staged_hunt import _apply_hit_filters, config_for_task

    pixel = 6.201171875e-07
    hits = [
        _square_hit(-3.390546875e-04, -3.379384765625e-04, 257.0, 0.55, pixel),
        _square_hit(2.34875e-04, -2.33138671875e-04, 425.0, 0.30, pixel),
        _square_hit(-3.086689453125e-04, 6.0771484375e-05, 48.0, 0.85, pixel),
        _square_hit(-3.0850830078125e-04, 6.046142578125e-05, 47.5, 0.55, pixel),
        _square_hit(-2.199921875e-04, 2.238369140625e-04, 450.0, 0.30, pixel),
        _square_hit(2.65880859375e-04, 2.697255859375e-04, 375.0, 0.30, pixel),
    ]
    cfg = config_for_task("try-hunt-patch-unetched", profile="deep")
    kept = _apply_hit_filters(hits, cfg=cfg, apply_max_radius=True)
    assert [h["radius_px"] for h in kept] == [48.0, 47.5]
    best, strong, cluster = cluster_consensus(kept, consensus_um=cfg.consensus_um)
    assert strong is True
    assert len(cluster) == 2
    assert best is not None
    assert best["radius_px"] == 48.0


def test_allowlist_for_task():
    assert "particle" in allowlist_for_task("try-hunt-particle-find")
    assert "gap_particle" in allowlist_for_task("try-hunt-gap-particle")
    assert "particle" in allowlist_for_task("try-hunt-gap-particle")
    square = allowlist_for_task("try-hunt-patch-unetched")
    assert "geometry" in square
    assert "particle" not in square


def test_unetched_keeps_a_square_and_particle_find_does_not():
    square = {
        "label": "unetched film",
        "note": "flat square, no pillars",
        "object_class": "geometry",
        "morphology": "unknown",
        "keep": True,
        "confidence": 0.9,
        "radius_px": 40.0,
    }
    assert filter_identity_hits([square], task_id="try-hunt-particle-find") == []
    kept = filter_identity_hits([square], task_id="try-hunt-patch-unetched")
    assert len(kept) == 1
    assert kept[0]["object_class"] == "geometry"


def test_filter_identity_structured_keep_false():
    hit = {
        "label": "corner",
        "note": "anything",
        "object_class": "geometry",
        "morphology": "unknown",
        "keep": False,
        "confidence": 0.9,
        "radius_px": 40.0,
    }
    assert filter_identity_hits([hit], task_id="try-hunt-particle-find") == []


def test_filter_identity_structured_wrong_class():
    hit = {
        "label": "fiber",
        "note": "",
        "object_class": "elongated",
        "morphology": "elongated",
        "keep": True,
        "confidence": 0.8,
        "radius_px": 50.0,
    }
    out = filter_identity_hits([hit], task_id="try-hunt-particle-find")
    assert out == []


def test_filter_identity_structured_particle_kept():
    hit = {
        "label": "bead",
        "note": "compact on comb",
        "object_class": "particle",
        "morphology": "compact",
        "on_geometry": True,
        "keep": True,
        "confidence": 0.7,
        "radius_px": 20.0,
    }
    kept = filter_identity_hits([hit], task_id="try-hunt-particle-find")
    assert len(kept) == 1


def test_filter_identity_elongated_morphology_dropped():
    hit = {
        "label": "debris",
        "note": "",
        "object_class": "particle",
        "morphology": "elongated",
        "keep": True,
        "confidence": 0.6,
        "radius_px": 30.0,
    }
    assert filter_identity_hits([hit], task_id="try-hunt-particle-find") == []


def test_filter_identity_missing_enums_uses_regex():
    """Legacy prose hits without keep/object_class still use regex."""
    corner = {
        "label": "feature",
        "note": "Bright pad corner with L-junction",
        "confidence": 0.9,
        "radius_px": 40.0,
    }
    bead = {
        "label": "loose particle",
        "note": "Compact oval bead on the surface",
        "confidence": 0.8,
        "radius_px": 20.0,
    }
    assert filter_identity_hits([corner], task_id="try-hunt-particle-find") == []
    assert len(filter_identity_hits([bead], task_id="try-hunt-particle-find")) == 1
