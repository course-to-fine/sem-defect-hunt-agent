"""Versioned SEM locate prompts with a locked twin coordinate contract.

Authoring guide: ``.cursor/skills/sem-vision-prompt/SKILL.md``.
Geometry SoT: ``docs/research/instrument-usage-guide.md`` §2.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

LOCATE_PROMPT_VERSION = "locate-prompt-v1"

# Fixed contract — tests assert these substrings stay stable.
COORDINATE_CONTRACT = (
    "Coordinate contract (twin geometry; untilted FOV only — tilt=rot=srot=0):\n"
    "- Image origin: top-left. u = column (px, increases right); "
    "v = row (px, increases down).\n"
    "- Image centre: u_c = width/2, v_c = height/2.\n"
    "- Twin map: image left/top ↔ higher stage X/Y. "
    "Feature stage: x = x0 - (u - u_c)·pixel, y = y0 - (v - v_c)·pixel "
    "with pixel = hfw/width.\n"
    "- Report pixel centres on the image grid you see; do not invent stage metres.\n"
    "- radius_px is approximate half-width of the target in pixels."
)

JSON_DETECTION_SCHEMA = (
    "Return a JSON object only (no markdown fences, no prose):\n"
    '{"detections":[{"u":<float>,"v":<float>,"radius_px":<float>,'
    '"label":<string>,"confidence":<0..1>,"note":<string>}]}\n'
    'If none, return {"detections":[]}.'
)

_GENERIC_CUE = (
    "Look for loose particles, beads, splatters, or other compact contaminants "
    "sitting on or above patterned MEMS / ASIC features. Ignore regular die "
    "geometry (pads, tracks, etched windows) unless something clearly foreign "
    "is attached."
)

_GAP_PARTICLE_CUE = (
    "Locate a particle smaller than 1 µm in a gap between MEMS / SOI electrode "
    "fingers. Prefer a compact foreign body sitting in the gap — not the "
    "electrode edges, finger tips, or regular etch scallops. Ignore dust far "
    "from finger gaps when a clearer in-gap candidate exists. Reject bright "
    "pad corners, finger tips, and etch scallops that are not in a finger gap."
)

_PARTICLE_FIND_CUE = (
    "Locate the centre of the large loose particle on the sample. Prefer the "
    "largest compact foreign body (bead, oval blob, debris) — including when it "
    "sits on MEMS comb fingers, pads, or other patterned structure. Size beats "
    "isolation: a bigger contaminant on the comb beats smaller dust on bare die. "
    "Reject die geometry alone: pad corners, L-junctions, track edges, etched "
    "windows, bare finger tips, and bright rectilinear borders with no foreign "
    "blob. Do not report an edge or corner as the particle. Report the particle "
    "centre only."
)

_CUE_BY_VARIANT: Mapping[str, str] = {
    "generic": _GENERIC_CUE,
    "contaminant": _GENERIC_CUE,
    "gap_particle": _GAP_PARTICLE_CUE,
    "try-hunt-gap-particle": _GAP_PARTICLE_CUE,
    "particle_find": _PARTICLE_FIND_CUE,
    "try-hunt-particle-find": _PARTICLE_FIND_CUE,
}


@dataclass(frozen=True)
class LocatePromptSpec:
    """Inputs for a repeatable locate vision prompt."""

    task_id: str = "generic"
    cue_variant: str | None = None
    briefing: str = ""
    width_px: int = 0
    height_px: int = 0
    detectors: tuple[str, ...] = ()
    mag: float | None = None
    hfw_m: float | None = None
    pixel_m: float | None = None
    stage_x_m: float | None = None
    stage_y_m: float | None = None
    extra_notes: str = ""

    def resolved_cue(self) -> str:
        key = (self.cue_variant or self.task_id or "generic").strip()
        if key in _CUE_BY_VARIANT:
            return _CUE_BY_VARIANT[key]
        if key.startswith("try-hunt-gap") or key.startswith("hunt-gap"):
            return _GAP_PARTICLE_CUE
        if key.startswith("try-hunt-particle") or key.startswith("hunt-particle"):
            return _PARTICLE_FIND_CUE
        return _GENERIC_CUE


@dataclass(frozen=True)
class LocatePromptBundle:
    system: str
    user: str
    version: str = LOCATE_PROMPT_VERSION
    cue: str = ""
    meta: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "system": self.system,
            "user": self.user,
            "cue": self.cue,
            "meta": dict(self.meta),
        }


def cue_for_task(task_id: str) -> str:
    """Return the stock locate cue for a practice task id."""
    return LocatePromptSpec(task_id=task_id).resolved_cue()


def build_locate_prompts(spec: LocatePromptSpec) -> LocatePromptBundle:
    """Build system/user prompts with the locked coordinate contract."""
    cue = spec.resolved_cue()
    dets = [d.upper() for d in spec.detectors if d]
    if len(dets) >= 2:
        view_line = (
            f"You are given aligned views in order: {', '.join(dets)}. "
            "ETD emphasizes topography (particles, cracks, relief); "
            "BSE emphasizes materials / Z contrast. "
            "Prefer contaminants visible or corroborated across views; "
            "report coordinates on the first (primary) image grid.\n"
        )
        inspect = "Inspect the provided SEM detector views "
    elif len(dets) == 1:
        view_line = f"Detector channel: {dets[0]}.\n"
        inspect = "Inspect one grayscale SEM tile "
    else:
        view_line = ""
        inspect = "Inspect one grayscale SEM tile "

    system = (
        "You are an SEM defect-hunt assistant. "
        f"{inspect}"
        "for foreign contaminants (loose particles, beads, splatters) "
        "or the task-specific target described below. "
        "Do not invent regular die features as contaminants. "
        "Respond with JSON only — no markdown fences, no prose. "
        f"Prompt version: {LOCATE_PROMPT_VERSION}."
    )

    size_line = ""
    if spec.width_px > 0 and spec.height_px > 0:
        size_line = (
            f"Image size: width={spec.width_px} px, height={spec.height_px} px "
            f"(u=column, v=row; centre ≈ ({spec.width_px / 2:g}, {spec.height_px / 2:g})).\n"
        )

    geom_bits: list[str] = []
    if spec.mag is not None:
        geom_bits.append(f"mag={spec.mag:g}")
    if spec.hfw_m is not None:
        geom_bits.append(f"hfw={spec.hfw_m:.6e} m")
    if spec.pixel_m is not None:
        geom_bits.append(f"pixel={spec.pixel_m:.6e} m")
    if spec.stage_x_m is not None and spec.stage_y_m is not None:
        geom_bits.append(
            f"stage_centre=({spec.stage_x_m:.6e}, {spec.stage_y_m:.6e}) m"
        )
    geom_line = (
        "Instrument context (do not recompute stage in the JSON): "
        + ", ".join(geom_bits)
        + ".\n"
        if geom_bits
        else ""
    )

    briefing_block = ""
    if spec.briefing.strip():
        briefing_block = (
            "Challenge / task briefing (context only; this is a sandbox tile):\n"
            f"{spec.briefing.strip()}\n\n"
        )

    notes = f"{spec.extra_notes.strip()}\n" if spec.extra_notes.strip() else ""

    user = (
        f"{briefing_block}"
        f"Task cue:\n{cue}\n\n"
        f"{view_line}"
        f"{size_line}"
        f"{geom_line}"
        f"{notes}"
        f"{COORDINATE_CONTRACT}\n\n"
        f"{JSON_DETECTION_SCHEMA}"
    )

    meta = {
        "task_id": spec.task_id,
        "cue_variant": spec.cue_variant or spec.task_id,
        "width_px": spec.width_px,
        "height_px": spec.height_px,
        "detectors": list(dets),
        "mag": spec.mag,
        "hfw_m": spec.hfw_m,
        "pixel_m": spec.pixel_m,
        "stage_x_m": spec.stage_x_m,
        "stage_y_m": spec.stage_y_m,
        "prompt_version": LOCATE_PROMPT_VERSION,
    }
    return LocatePromptBundle(
        system=system,
        user=user,
        version=LOCATE_PROMPT_VERSION,
        cue=cue,
        meta=meta,
    )


def build_locate_prompts_from_tile_meta(
    briefing: str,
    *,
    tile_meta: Mapping[str, Any] | None = None,
    detectors: Sequence[str] | None = None,
    task_id: str = "generic",
    cue_variant: str | None = None,
) -> LocatePromptBundle:
    """Adapter used by mosaic / probe callers that pass tile_meta dicts."""
    meta = dict(tile_meta or {})
    shape = meta.get("shape") or [0, 0]
    w = int(meta.get("width") or meta.get("view_width") or (shape[1] if len(shape) > 1 else 0) or 0)
    h = int(meta.get("height") or meta.get("view_height") or (shape[0] if len(shape) > 0 else 0) or 0)
    dets = tuple(detectors or meta.get("detectors") or ())
    return build_locate_prompts(
        LocatePromptSpec(
            task_id=task_id,
            cue_variant=cue_variant,
            briefing=briefing,
            width_px=w,
            height_px=h,
            detectors=dets,
            mag=_as_float(meta.get("mag")),
            hfw_m=_as_float(meta.get("hfw")),
            pixel_m=_as_float(meta.get("pixel")),
            stage_x_m=_as_float(meta.get("stage_x") or meta.get("stageX")),
            stage_y_m=_as_float(meta.get("stage_y") or meta.get("stageY")),
        )
    )


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
