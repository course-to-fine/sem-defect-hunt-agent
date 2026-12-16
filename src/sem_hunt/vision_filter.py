"""Post-filters for SEM locate vision hits (geometry reject / particle keep)."""

from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

# Task → allowed object_class values for structured (locate-prompt-v2) hits.
_ALLOWLIST_BY_TASK: Mapping[str, frozenset[str]] = {
    "generic": frozenset({"particle"}),
    "contaminant": frozenset({"particle"}),
    "particle_find": frozenset({"particle"}),
    "try-hunt-particle-find": frozenset({"particle"}),
    "hunt-particle-find": frozenset({"particle"}),
    "gap_particle": frozenset({"gap_particle", "particle"}),
    "try-hunt-gap-particle": frozenset({"gap_particle", "particle"}),
    "hunt-gap-particle": frozenset({"gap_particle", "particle"}),
}

# Tasks that require compact morphology when structured fields are present.
_COMPACT_TASKS = frozenset(
    {
        "generic",
        "contaminant",
        "particle_find",
        "try-hunt-particle-find",
        "hunt-particle-find",
        "gap_particle",
        "try-hunt-gap-particle",
        "hunt-gap-particle",
    }
)


def allowlist_for_task(task_id: str) -> frozenset[str]:
    """Return allowed ``object_class`` values for a locate task id."""
    key = (task_id or "generic").strip()
    if key in _ALLOWLIST_BY_TASK:
        return _ALLOWLIST_BY_TASK[key]
    if key.startswith("try-hunt-gap") or key.startswith("hunt-gap"):
        return frozenset({"gap_particle", "particle"})
    if key.startswith("try-hunt-particle") or key.startswith("hunt-particle"):
        return frozenset({"particle"})
    return frozenset({"particle"})


def has_structured_identity(hit: Mapping[str, Any]) -> bool:
    """True when locate-v2 classification fields are present on the hit."""
    if hit.get("keep") is not None:
        return True
    cls = str(hit.get("object_class") or "").strip()
    return bool(cls)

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

# Coarse mag-100 often labels finger/track tips as large "particles" (a9b r=55).
_FINGER_TIP_RE = re.compile(
    r"\b("
    r"(?:top|bottom|end|tip)\s+of\s+(?:a\s+|the\s+)?"
    r"(?:faint\s+|bright\s+|thin\s+|vertical\s+)*"
    r"(?:vertical\s+)?(?:line|finger|streak)"
    r"|vertical\s+(?:bright\s+|faint\s+|thin\s+)*(?:line|finger|streak)"
    r"|vertical\s+finger(?:-like)?(?:\s+lines?)?"
    r"|finger(?:-like)?\s+lines?"
    r"|finger\s+tip"
    r")\b",
    re.IGNORECASE,
)

_AWAY_FROM_GEO_RE = re.compile(
    r"\baway\s+from\b.*\b(?:border|edge|finger|track|pad|geometry)\b",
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


def is_finger_tip_fp(hit: Mapping[str, Any]) -> bool:
    """True for coarse finger/track-tip FPs that outrank real beads under prefer_largest."""
    text = _text_of(hit)
    if not text.strip():
        return False
    if not _FINGER_TIP_RE.search(text):
        return False
    # Keep when the model explicitly places a compact bead away from geometry.
    if _AWAY_FROM_GEO_RE.search(text) and _COMPACT_MORPH_RE.search(text):
        return False
    return True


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
    if is_geometry_hit(hit) or is_elongated_noncompact(hit) or is_finger_tip_fp(hit):
        return False
    return bool(_PARTICLE_RE.search(text)) or not bool(_GEOMETRY_RE.search(text))


def filter_geometry_hits(
    hits: Sequence[Mapping[str, Any]],
    *,
    reject_geometry: bool = True,
) -> list[dict[str, Any]]:
    """Drop geometry / elongated / finger-tip FP hits when ``reject_geometry`` is True.

    Legacy regex path used when structured classification fields are absent.
    Prefer ``filter_identity_hits`` for locate-prompt-v2.
    """
    out: list[dict[str, Any]] = []
    for h in hits:
        d = dict(h)
        if reject_geometry and is_geometry_hit(d):
            d["filtered"] = "geometry"
            continue
        if reject_geometry and is_elongated_noncompact(d):
            d["filtered"] = "elongated"
            continue
        if reject_geometry and is_finger_tip_fp(d):
            d["filtered"] = "finger_tip"
            continue
        out.append(d)
    return out


def _reject_structured(
    hit: Mapping[str, Any],
    *,
    allowlist: frozenset[str],
    require_compact: bool,
) -> str | None:
    """Return a filter reason code, or None to keep."""
    keep = hit.get("keep")
    if keep is False:
        return "keep_false"
    cls = str(hit.get("object_class") or "").strip().lower()
    if cls and cls not in allowlist:
        return "object_class"
    morph = str(hit.get("morphology") or "").strip().lower()
    if require_compact and morph == "elongated":
        return "elongated"
    return None


def filter_identity_hits(
    hits: Sequence[Mapping[str, Any]],
    *,
    task_id: str = "generic",
    reject_geometry: bool = True,
    allowlist: frozenset[str] | None = None,
    require_compact: bool | None = None,
) -> list[dict[str, Any]]:
    """Drop non-target hits via structured enums, with regex fallback.

    When a hit carries ``keep`` and/or ``object_class`` (locate-prompt-v2),
    decide from those fields. Otherwise fall back to
    :func:`filter_geometry_hits` regex helpers.
    """
    if not reject_geometry:
        return [dict(h) for h in hits]
    key = (task_id or "generic").strip()
    allowed = allowlist if allowlist is not None else allowlist_for_task(key)
    if require_compact is not None:
        compact = bool(require_compact)
    else:
        compact = key in _COMPACT_TASKS or key.startswith(("try-hunt-", "hunt-"))
    out: list[dict[str, Any]] = []
    for h in hits:
        d = dict(h)
        if has_structured_identity(d):
            reason = _reject_structured(
                d, allowlist=allowed, require_compact=compact
            )
            if reason is not None:
                d["filtered"] = reason
                continue
            out.append(d)
            continue
        # Legacy free-text path.
        legacy = filter_geometry_hits([d], reject_geometry=True)
        if not legacy:
            if is_geometry_hit(d):
                d["filtered"] = "geometry"
            elif is_elongated_noncompact(d):
                d["filtered"] = "elongated"
            elif is_finger_tip_fp(d):
                d["filtered"] = "finger_tip"
            else:
                d["filtered"] = "geometry"
            continue
        out.append(legacy[0])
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
