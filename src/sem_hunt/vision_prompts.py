"""Versioned SEM locate prompts with a locked twin coordinate contract.

Authoring guide: ``.cursor/skills/sem-vision-prompt/SKILL.md``.
Geometry SoT: ``docs/research/instrument-usage-guide.md`` §2.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

LOCATE_PROMPT_VERSION = "locate-prompt-v2"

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

CLASSIFICATION_CONTRACT = (
    "Classification fields (required on every detection):\n"
    "- object_class: one of particle | gap_particle | geometry | elongated | other.\n"
    "- morphology: one of compact | elongated | unknown.\n"
    "- on_geometry: true if the feature sits on pads/tracks/fingers/die structure.\n"
    "- keep: true only if this detection matches the task cue target; "
    "false for die geometry, bare finger tips, elongated comb/fiber mislabels, "
    "or other non-targets for this cue.\n"
    "- label/note: short free text (optional debug); do not rely on prose for keep."
)

JSON_DETECTION_SCHEMA = (
    "Return a JSON object only (no markdown fences, no prose):\n"
    '{"detections":[{"u":<float>,"v":<float>,"radius_px":<float>,'
    '"object_class":<"particle"|"gap_particle"|"geometry"|"elongated"|"other">,'
    '"morphology":<"compact"|"elongated"|"unknown">,'
    '"on_geometry":<bool>,"keep":<bool>,'
    '"label":<string>,"confidence":<0..1>,"note":<string>}]}\n'
    'If none, return {"detections":[]}.'
)

_GENERIC_CUE = (
    "Look for loose particles, beads, splatters, or other compact contaminants "
    "sitting on or above patterned MEMS / ASIC features. Ignore regular die "
    "geometry (pads, tracks, etched windows) unless something clearly foreign "
    "is attached. Set keep=false for die geometry / finger tips / non-targets; "
    "object_class=particle and morphology=compact when keeping a contaminant."
)

_GAP_PARTICLE_CUE = (
    "Locate a particle smaller than 1 µm in a gap between MEMS / SOI electrode "
    "fingers. Prefer a compact foreign body sitting in the gap — not the "
    "electrode edges, finger tips, or regular etch scallops. Ignore dust far "
    "from finger gaps when a clearer in-gap candidate exists. Reject bright "
    "pad corners, finger tips, and etch scallops that are not in a finger gap. "
    "Set keep=true only for an in-gap foreign body (object_class=gap_particle "
    "or particle, morphology=compact); keep=false for geometry and finger tips."
)

_PARTICLE_FIND_CUE = (
    "Locate the centre of the large loose particle on the sample. Prefer the "
    "largest compact foreign body (bead, oval blob, debris) — including when it "
    "sits on MEMS comb fingers, pads, or other patterned structure. Size beats "
    "isolation: a bigger contaminant on the comb beats smaller dust on bare die. "
    "Reject die geometry alone: pad corners, L-junctions, track edges, etched "
    "windows, bare finger tips, and bright rectilinear borders with no foreign "
    "blob. Do not report an edge or corner as the particle. Report the particle "
    "centre only. Set keep=true only for the compact foreign particle "
    "(object_class=particle, morphology=compact); keep=false for geometry, "
    "elongated comb/fiber, and bare finger tips."
)

_UNETCHED_CUE = (
    "Locate the unetched square: one flat film patch with no pillars, in the "
    "dark film beside the metalens disc. It is not a bright speck inside the "
    "pillar texture. At survey magnification the square is tens of pixels on "
    "a side. Report its centre. radius_px is half the side length in pixels. "
    "Set keep=true only for that flat film square (object_class=geometry or "
    "other, morphology=unknown). Set keep=false for the pillar disc, bright "
    "specks on the disc, loose particles, dust, and the small instrument "
    "cross (+) in the field."
)

_ETCHED_CUE = (
    "The answer is the stage position that places one square at the image "
    "centre. That square is bare substrate: both the film and the pillars "
    "are missing, flat against the textured nanopillar field. radius_px is "
    "half the side length in pixels. Report the centre of the hole. "
    "Set keep=true only for that bare-substrate square (object_class=geometry "
    "or other, morphology=unknown). Set keep=false for dust on top of the "
    "pattern (bright edges, irregular), the pillar disc, the intact pillar "
    "array, a bright flat film patch that still has no hole, loose particles, "
    "and the instrument cross (+)."
)

_CUE_BY_VARIANT: Mapping[str, str] = {
    "generic": _GENERIC_CUE,
    "contaminant": _GENERIC_CUE,
    "gap_particle": _GAP_PARTICLE_CUE,
    "try-hunt-gap-particle": _GAP_PARTICLE_CUE,
    "particle_find": _PARTICLE_FIND_CUE,
    "try-hunt-particle-find": _PARTICLE_FIND_CUE,
    "try-hunt-patch-unetched": _UNETCHED_CUE,
    "hunt-patch-unetched": _UNETCHED_CUE,
    "try-hunt-patch-etched": _ETCHED_CUE,
    "hunt-patch-etched": _ETCHED_CUE,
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
    # "" or "falsecolor". False-color is one RGB image on the ETD grid.
    fusion: str = ""

    def resolved_cue(self) -> str:
        key = (self.cue_variant or self.task_id or "generic").strip()
        if key in _CUE_BY_VARIANT:
            return _CUE_BY_VARIANT[key]
        if key.startswith("try-hunt-gap") or key.startswith("hunt-gap"):
            return _GAP_PARTICLE_CUE
        if "patch-unetched" in key:
            return _UNETCHED_CUE
        if "patch-etched" in key:
            return _ETCHED_CUE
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


def build_vision_retry_notes(
    rejected: Sequence[Mapping[str, Any]],
    *,
    task_id: str = "generic",
) -> str:
    """Same-frame re-ask notes after identity filter emptied the hit list.

    Appended to ``LocatePromptSpec.extra_notes`` for one bounded vision retry.
    """
    lines: list[str] = [
        "RETRY (same frame): prior detections were rejected by the identity filter.",
        "Do not re-report bare finger tips, pad corners, elongated comb/fiber, "
        "or die geometry as keep=true.",
        "Look again for a compact foreign particle "
        "(object_class=particle or gap_particle as appropriate, "
        "morphology=compact, keep=true).",
    ]
    cue_key = (task_id or "generic").strip()
    if "patch-unetched" in cue_key or "patch-etched" in cue_key:
        lines.append(
            "Look again for the one anomalous square (flat unetched film, or a "
            "square missing both film and pillars). Do not keep a loose particle."
        )
    elif cue_key.startswith(("try-hunt-particle", "hunt-particle")) or cue_key in {
        "particle_find",
    }:
        lines.append(
            "Prefer the largest compact bead/blob even if it sits on comb fingers."
        )
    if rejected:
        lines.append("Rejected detections (do not repeat these mistakes):")
        for h in list(rejected)[:8]:
            u = h.get("u", h.get("image_u"))
            v = h.get("v", h.get("image_v"))
            cls = h.get("object_class") or "?"
            morph = h.get("morphology") or "?"
            keep = h.get("keep")
            reason = h.get("filtered") or "rejected"
            note = str(h.get("note") or h.get("label") or "")[:80]
            lines.append(
                f"- (u,v)=({u},{v}) class={cls} morph={morph} keep={keep} "
                f"reason={reason} note={note!r}"
            )
    return "\n".join(lines)


def build_locate_prompts(spec: LocatePromptSpec) -> LocatePromptBundle:
    """Build system/user prompts with the locked coordinate contract."""
    cue = spec.resolved_cue()
    dets = [d.upper() for d in spec.detectors if d]
    fusion = (spec.fusion or "").strip().lower()
    if fusion not in ("", "falsecolor"):
        raise ValueError(f"unknown fusion mode: {fusion}")
    if fusion == "falsecolor":
        view_line = (
            "Single false-color image: red = ETD topography, "
            "green = BSE Z contrast, blue = 0. "
            "Coordinates are on this image grid.\n"
        )
        inspect = "Inspect one false-color SEM tile "
    elif len(dets) >= 2:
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
        "Fill object_class, morphology, on_geometry, and keep on every detection. "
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
        f"{CLASSIFICATION_CONTRACT}\n\n"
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
        "fusion": fusion,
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
    fusion = str(meta.get("fusion") or "")
    return build_locate_prompts(
        LocatePromptSpec(
            task_id=task_id,
            cue_variant=cue_variant,
            briefing=briefing,
            width_px=w,
            height_px=h,
            detectors=dets,
            fusion=fusion,
            mag=_as_float(meta.get("mag")),
            hfw_m=_as_float(meta.get("hfw")),
            pixel_m=_as_float(meta.get("pixel")),
            stage_x_m=_as_float(meta.get("stage_x") or meta.get("stageX")),
            stage_y_m=_as_float(meta.get("stage_y") or meta.get("stageY")),
        )
    )


CONTEXT_PROMPT_VERSION = "context-prompt-v1"

CONTEXT_JSON_SCHEMA = (
    "Return a JSON object only (no markdown fences, no prose):\n"
    '{"keep":<bool>,"u":<float>,"v":<float>,"radius_px":<float>,"note":"<string>"}\n'
    "keep is true only when the centered object is the flat unetched film "
    "square beside the metalens disc, with film around it. keep is false for "
    "the pillar disc, the instrument cross, a bright speck, dust, or anything "
    "else. u and v are the centre of that object in pixels. radius_px is its "
    "half-width. This is a context check, not a length."
)


@dataclass(frozen=True)
class ContextPromptBundle:
    version: str
    system: str
    user: str


def build_context_prompts(*, width_px: int, height_px: int) -> ContextPromptBundle:
    """Context check on a centered, zoomed-out frame. Not a locate or a length."""
    system = "\n".join(
        [
            "You check one prepared SEM frame.",
            f"Prompt version: {CONTEXT_PROMPT_VERSION}.",
            "The stage is centered on a candidate and the field is zoomed out.",
            "Decide whether that candidate is the unetched film square.",
            CONTEXT_JSON_SCHEMA,
        ]
    )
    user = "\n".join(
        [
            f"Image size: width={int(width_px)} px, height={int(height_px)} px.",
            "u increases right, v increases down, origin top-left.",
            "Do not report a length in metres.",
        ]
    )
    return ContextPromptBundle(version=CONTEXT_PROMPT_VERSION, system=system, user=user)


def parse_context_json(text: str) -> dict[str, Any]:
    """Pull keep, u, v, radius_px from a context reply. Raises ValueError."""
    raw = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if fenced:
        raw = fenced.group(1)
    else:
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            raw = raw[start : end + 1]
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("context JSON was not an object")
    return {
        "keep": bool(data["keep"]),
        "u": float(data["u"]),
        "v": float(data["v"]),
        "radius_px": float(data["radius_px"]),
        "note": str(data.get("note") or ""),
    }


MEASURE_PROMPT_VERSION = "measure-prompt-v2"

MEASURE_JSON_SCHEMA = (
    "Return a JSON object only (no markdown fences, no prose):\n"
    '{"edge_u0":<float>,"edge_u1":<float>,"error_px":<float>,"note":"<string>"}\n'
    "edge_u0 and edge_u1 are the vertical edges of the unetched film square "
    "(column pixels, top-left origin). The span is horizontal. error_px is "
    "your uncertainty of that span in pixels, at least 1. note is one short "
    "sentence. Do not invent stage metres."
)


@dataclass(frozen=True)
class MeasurePromptBundle:
    version: str
    system: str
    user: str


def build_measure_prompts(
    *,
    width_px: int,
    height_px: int,
    pixel_m: float | None,
    n_frames: int = 1,
) -> MeasurePromptBundle:
    """Length prompt for the unetched square. Not a locate contract.

    ``n_frames`` above 1 sends that many repeats of the same field in order.
    The model is told to ignore a band that is not in the same place on all of them.
    """
    pixel = "unknown" if pixel_m is None else f"{pixel_m:.6e} m/px"
    count = max(1, int(n_frames))
    if count == 1:
        opener = "You measure one SEM frame."
        repeats = "One frame of the measure field."
    else:
        opener = f"You measure {count} repeats of the same SEM field, in order."
        repeats = (
            f"{count} frames of the same pose are attached, in order. "
            "A horizontal band that is not in the same rows on every frame is scan noise, "
            "not an edge. Report the vertical edges that agree across the frames."
        )
    system = "\n".join(
        [
            opener,
            f"Prompt version: {MEASURE_PROMPT_VERSION}.",
            "The target is the flat unetched film square beside the metalens disc.",
            "It is not the pillar disc, not the instrument cross, and not a bright speck.",
            "The square should have film on every side.",
            repeats,
            MEASURE_JSON_SCHEMA,
        ]
    )
    user = "\n".join(
        [
            f"Image size: width={int(width_px)} px, height={int(height_px)} px.",
            f"Frames: {count}.",
            f"Pixel size: {pixel}. Report edges in pixels, not metres.",
            "u increases right, v increases down, origin top-left.",
        ]
    )
    return MeasurePromptBundle(version=MEASURE_PROMPT_VERSION, system=system, user=user)


def parse_measure_json(text: str) -> dict[str, Any]:
    """Pull edge_u0, edge_u1, error_px from a model reply. Raises ValueError."""
    raw = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL)
    if fenced:
        raw = fenced.group(1)
    else:
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            raw = raw[start : end + 1]
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("measure JSON was not an object")
    edge_u0 = float(data["edge_u0"])
    edge_u1 = float(data["edge_u1"])
    error_px = float(data["error_px"])
    if edge_u1 < edge_u0:
        edge_u0, edge_u1 = edge_u1, edge_u0
    return {
        "edge_u0": edge_u0,
        "edge_u1": edge_u1,
        "error_px": max(error_px, 1.0),
        "note": str(data.get("note") or ""),
    }


STITCH_PROMPT_VERSION = "stitch-prompt-v1"


def build_stitch_prompts(
    *,
    width_px: int,
    height_px: int,
    geom_step_u: float | None = None,
    geom_step_v: float | None = None,
) -> tuple[str, str]:
    """Prompt a vision model for the overlap that makes survey tiles continuous.

    ``step_u_px`` / ``step_v_px`` are full-resolution shifts to the image-right
    and image-down neighbours. They are smaller than the tile when fields overlap.
    """
    geom = ""
    if geom_step_u is not None and geom_step_v is not None:
        geom = (
            f"A stage-only prediction is step_u_px={geom_step_u:.0f}, "
            f"step_v_px={geom_step_v:.0f}. Correct it if the shared edge disagrees.\n"
        )
    system = (
        f"SEM mosaic stitch ({STITCH_PROMPT_VERSION}). "
        "Align overlapping survey tiles into one continuous image. "
        "Reply with one JSON object and no other text.\n"
        "Image origin is top-left. u increases right, v increases down.\n"
        "Twin geometry: image left is higher stage X, image top is higher stage Y.\n"
        "Keys: step_u_px (number), step_v_px (number), note (string).\n"
        "step_u_px is the full-resolution column shift from a tile to the tile "
        "on its image-right. step_v_px is the full-resolution row shift to the "
        "tile below it. Both are positive and smaller than the tile size when "
        "the fields overlap."
    )
    user = (
        f"Each tile is {int(width_px)} by {int(height_px)} pixels.\n"
        f"{geom}"
        "Image 1 abuts every tile with no overlap, so shared structure is repeated.\n"
        "Image 2 is the origin field. Image 3 is the image-right neighbour. "
        "Image 4 is the neighbour below.\n"
        "Choose steps so a feature that crosses an edge continues on the neighbour."
    )
    return system, user


def parse_stitch_json(text: str) -> dict[str, Any]:
    """Parse a stitch reply into step_u_px, step_v_px, and note."""
    raw = (text or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw, re.IGNORECASE)
    if fence:
        raw = fence.group(1).strip()
    else:
        start = raw.find("{")
        end = raw.rfind("}")
        if start >= 0 and end > start:
            raw = raw[start : end + 1]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        data = _stitch_steps_from_text(raw)
    if not isinstance(data, dict):
        raise ValueError("stitch JSON was not an object")
    if "step_u_px" not in data or "step_v_px" not in data:
        data = {**_stitch_steps_from_text(raw), **data}
    return {
        "step_u_px": float(data["step_u_px"]),
        "step_v_px": float(data["step_v_px"]),
        "note": str(data.get("note") or ""),
    }


def _stitch_steps_from_text(raw: str) -> dict[str, Any]:
    """Pull step numbers out of a reply that ran out of tokens mid-string."""
    found: dict[str, Any] = {}
    for key in ("step_u_px", "step_v_px"):
        match = re.search(rf"{key}\"?\s*[:=]\s*(-?\d+(?:\.\d+)?)", raw)
        if match:
            found[key] = float(match.group(1))
    if "step_u_px" not in found or "step_v_px" not in found:
        raise ValueError("stitch reply did not include step_u_px and step_v_px")
    note = re.search(r'"note"\s*:\s*"([^"]*)', raw)
    found["note"] = note.group(1) if note else ""
    return found


def _as_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
