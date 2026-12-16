"""Post-filters for SEM locate vision hits (geometry reject / particle keep)."""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

_GEOMETRY_RE = re.compile(
    r"\b("
    r"corner|edge|pad|track|finger|die|window|etch|scallop|junction|"
    r"l-?junction|electrode|mesa|trench|border|perimeter|wall"
    r")\b",
    re.IGNORECASE,
)

_PARTICLE_RE = re.compile(
    r"\b("
    r"particle|bead|blob|contaminant|compact|oval|sphere|dust|debris|"
    r"foreign|loose|splatter"
    r")\b",
    re.IGNORECASE,
)


def _text_of(hit: Mapping[str, Any]) -> str:
    parts = [
        str(hit.get("label") or ""),
        str(hit.get("note") or ""),
    ]
    return " ".join(parts)


def is_geometry_hit(hit: Mapping[str, Any]) -> bool:
    """True if label/note clearly describe die geometry rather than a particle."""
    text = _text_of(hit)
    if not text.strip():
        return False
    geo = bool(_GEOMETRY_RE.search(text))
    part = bool(_PARTICLE_RE.search(text))
    # Explicit geometry without particle language → reject.
    if geo and not part:
        return True
    # Both: reject if geometry words dominate (e.g. "particle on pad corner").
    if geo and part:
        # Prefer keep when particle words present unless note screams corner/edge-only.
        if re.search(r"\b(pad\s+corner|die\s+corner|l-?shaped|l-?junction)\b", text, re.I):
            return True
        return False
    return False


def is_particle_like(hit: Mapping[str, Any]) -> bool:
    text = _text_of(hit)
    if not text.strip():
        # Empty note: allow through size/conf gates later.
        return True
    if is_geometry_hit(hit):
        return False
    return bool(_PARTICLE_RE.search(text)) or not bool(_GEOMETRY_RE.search(text))


def filter_geometry_hits(
    hits: Sequence[Mapping[str, Any]],
    *,
    reject_geometry: bool = True,
) -> list[dict[str, Any]]:
    """Drop geometry-labelled hits when ``reject_geometry`` is True."""
    out: list[dict[str, Any]] = []
    for h in hits:
        d = dict(h)
        if reject_geometry and is_geometry_hit(d):
            d["filtered"] = "geometry"
            continue
        out.append(d)
    return out


def physical_size_m(hit: Mapping[str, Any]) -> float:
    """Approximate half-width in metres: radius_px * pixel."""
    radius = float(hit.get("radius_px") or 0.0)
    pixel = float(hit.get("pixel") or hit.get("pixel_m") or 0.0)
    return abs(radius) * abs(pixel)


def hit_rank_physical(
    hit: Mapping[str, Any],
    *,
    prefer_largest: bool = True,
) -> tuple[float, float]:
    """Sort key: (physical size, confidence) when prefer_largest else (conf, size)."""
    size = physical_size_m(hit)
    conf = float(hit.get("confidence") or 0.0)
    if prefer_largest:
        return (size, conf)
    return (conf, size)


def cluster_consensus(
    hits: Sequence[Mapping[str, Any]],
    *,
    consensus_um: float = 5.0,
) -> tuple[dict[str, Any] | None, bool, list[dict[str, Any]]]:
    """Pick best physical-size hit; ``strong`` if ≥2 hits agree within ``consensus_um``.

    Returns ``(best, strong_consensus, cluster_members)``.
    """
    if not hits:
        return None, False, []
    ranked = sorted(
        (dict(h) for h in hits),
        key=lambda h: hit_rank_physical(h, prefer_largest=True),
        reverse=True,
    )
    best = ranked[0]
    bx = float(best.get("stage_x") or 0.0)
    by = float(best.get("stage_y") or 0.0)
    tol = float(consensus_um) * 1e-6
    cluster = [best]
    for h in ranked[1:]:
        dx = float(h.get("stage_x") or 0.0) - bx
        dy = float(h.get("stage_y") or 0.0) - by
        if (dx * dx + dy * dy) ** 0.5 <= tol:
            cluster.append(h)
    strong = len(cluster) >= 2
    return best, strong, cluster
