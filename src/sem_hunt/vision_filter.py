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

# Compact morphology required to keep a hit that also mentions die geometry.
_COMPACT_MORPH_RE = re.compile(
    r"\b(bead|sphere|oval|compact|round(?:ed)?\s+blob)\b",
    re.IGNORECASE,
)

# Die landmarks only — bare "edge" is too broad ("left edge of the frame",
# "top edge on bare die") and was killing real compact particles (seed80).
_EDGE_CORNER_RE = re.compile(
    r"\b("
    r"corner|junction|l-?shaped|l-?junction|"
    r"pad\s+corner|die\s+corner|"
    r"pad\s+edge|track\s+edge|die\s+edge|window\s+edge|"
    r"finger\s+tip"
    r")\b",
    re.IGNORECASE,
)

# FOV-spanning comb/fiber mislabels outrank compact beads under prefer_largest.
_ELONGATED_RE = re.compile(
    r"\b("
    r"elongated|fiber|fibre|"
    r"diagonal(?:\s+\w+){0,3}\s+(?:body|band|strip|beam)|"
    r"ribbed(?:\s+\w+){0,2}\s+(?:body|band)|"
    r"striped(?:\s+\w+){0,2}\s+(?:body|band|strip)"
    r")\b",
    re.IGNORECASE,
)

# "rather than compact" / "not compact" must not count as compact morphology.
_NONCOMPACT_CLAIM_RE = re.compile(
    r"\b(?:rather\s+than|not|non-)\s*compact\b",
    re.IGNORECASE,
)


def _text_of(hit: Mapping[str, Any]) -> str:
    parts = [
        str(hit.get("label") or ""),
        str(hit.get("note") or ""),
    ]
    return " ".join(parts)


def is_elongated_noncompact(hit: Mapping[str, Any]) -> bool:
    """True for elongated/fiber/diagonal-band labels without compact morphology."""
    text = _text_of(hit)
    if not text.strip():
        return False
    if not _ELONGATED_RE.search(text):
        return False
    if _NONCOMPACT_CLAIM_RE.search(text):
        return True
    return not bool(_COMPACT_MORPH_RE.search(text))


def is_geometry_hit(hit: Mapping[str, Any]) -> bool:
    """True if label/note clearly describe die geometry rather than a particle.

    Hits that mention geometry are kept only when they also claim compact
    morphology (bead/sphere/oval/compact) and do not mention corner/junction/
    pad-or-track edge landmarks.
    """
    text = _text_of(hit)
    if not text.strip():
        return False
    geo = bool(_GEOMETRY_RE.search(text))
    part = bool(_PARTICLE_RE.search(text))
    if not geo:
        return False
    # Geometry without particle language → reject.
    if not part:
        return True
    # Geometry + particle: require compact morphology and no die landmark.
    if _EDGE_CORNER_RE.search(text):
        return True
    if not _COMPACT_MORPH_RE.search(text):
        return True
    return False


def is_particle_like(hit: Mapping[str, Any]) -> bool:
    text = _text_of(hit)
    if not text.strip():
        # Empty note: allow through size/conf gates later.
        return True
    if is_geometry_hit(hit) or is_elongated_noncompact(hit):
        return False
    return bool(_PARTICLE_RE.search(text)) or not bool(_GEOMETRY_RE.search(text))


def filter_geometry_hits(
    hits: Sequence[Mapping[str, Any]],
    *,
    reject_geometry: bool = True,
) -> list[dict[str, Any]]:
    """Drop geometry / elongated-noncompact hits when ``reject_geometry`` is True."""
    out: list[dict[str, Any]] = []
    for h in hits:
        d = dict(h)
        if reject_geometry and is_geometry_hit(d):
            d["filtered"] = "geometry"
            continue
        if reject_geometry and is_elongated_noncompact(d):
            d["filtered"] = "elongated"
            continue
        out.append(d)
    return out


def physical_size_m(hit: Mapping[str, Any]) -> float:
    """Approximate half-width in metres: radius_px * pixel."""
    radius = float(hit.get("radius_px") or 0.0)
    pixel = float(hit.get("pixel") or hit.get("pixel_m") or 0.0)
    return abs(radius) * abs(pixel)


def is_singleton_large(
    hit: Mapping[str, Any],
    *,
    min_conf: float = 0.35,
    min_radius_px: float = 12.0,
    min_radius_m: float = 2e-6,
    min_radius_px_floor: float = 8.0,
) -> bool:
    """True if a weak-consensus singleton is still large enough to slew on.

    Requires confidence ≥ ``min_conf`` and either ``radius_px ≥ min_radius_px``
    or (``radius_px ≥ min_radius_px_floor`` and physical radius ≥ ``min_radius_m``).
    The px floor blocks low-mag dust that looks large in metres (a8: 4.5 px slew).
    """
    conf = float(hit.get("confidence") or 0.0)
    if conf < float(min_conf):
        return False
    radius_px = float(hit.get("radius_px") or 0.0)
    if radius_px >= float(min_radius_px):
        return True
    if radius_px >= float(min_radius_px_floor) and physical_size_m(hit) >= float(
        min_radius_m
    ):
        return True
    return False


def is_unique_largest(
    hits: Sequence[Mapping[str, Any]],
    best: Mapping[str, Any],
    *,
    size_ratio: float = 1.5,
) -> bool:
    """True if ``best`` is clearly larger than the next physical-size candidate.

    Grid cells rarely re-detect the same particle within tens of µm (stage
    spacing is hundreds of µm), so consensus stays weak. A unique size peak is
    the next-best slew prior before mid corroboration.
    """
    if size_ratio <= 1.0:
        return True
    sizes = sorted((physical_size_m(h) for h in hits), reverse=True)
    if not sizes:
        return False
    best_size = physical_size_m(best)
    if best_size <= 0:
        return False
    if len(sizes) == 1:
        return True
    second = float(sizes[1])
    if second <= 0:
        return True
    return best_size >= float(size_ratio) * second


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
