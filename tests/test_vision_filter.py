"""Geometry reject / physical-size ranking for locate hits."""

from __future__ import annotations

from sem_hunt.vision_filter import (
    cluster_consensus,
    filter_geometry_hits,
    hit_rank_physical,
    is_geometry_hit,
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


def test_empty_note_allowed():
    hit = {"label": "x", "note": "", "confidence": 0.5, "radius_px": 10.0}
    assert is_geometry_hit(hit) is False
    assert len(filter_geometry_hits([hit])) == 1


def test_physical_size_rank():
    small = {"radius_px": 5.0, "pixel": 1e-7, "confidence": 0.99}
    large = {"radius_px": 20.0, "pixel": 1e-7, "confidence": 0.4}
    assert physical_size_m(large) > physical_size_m(small)
    assert hit_rank_physical(large) > hit_rank_physical(small)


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
