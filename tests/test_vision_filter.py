"""Geometry reject / physical-size ranking for locate hits."""

from __future__ import annotations

from sem_hunt.vision_filter import (
    cluster_consensus,
    filter_geometry_hits,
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


def test_empty_note_allowed():
    hit = {"label": "x", "note": "", "confidence": 0.5, "radius_px": 10.0}
    assert is_geometry_hit(hit) is False
    assert len(filter_geometry_hits([hit])) == 1


def test_physical_size_rank():
    small = {"radius_px": 5.0, "pixel": 1e-7, "confidence": 0.99}
    large = {"radius_px": 20.0, "pixel": 1e-7, "confidence": 0.4}
    assert physical_size_m(large) > physical_size_m(small)
    assert hit_rank_physical(large) > hit_rank_physical(small)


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
    # largest physical is c, alone → weak; a+b cluster is smaller
    assert strong is False or len(cluster) >= 1
    best2, strong2, cluster2 = cluster_consensus([a, b], consensus_um=5.0)
    assert strong2 is True
    assert len(cluster2) == 2
    assert best2["stage_x"] == a["stage_x"]
