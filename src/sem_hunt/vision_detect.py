"""Offline multimodal vision contaminant scoring on mosaic tiles.

Uses the Anthropic Messages API (optional ``vision`` uv group). Challenge
briefings condition the prompt. Classical ``survey_detect`` stays a cheap
prior only — vision hits are labelled ``vision:*`` in ``map.json``.

Never starts a challenge. Never logs API keys.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from sem_hunt.survey_detect import (
    Blob,
    blobs_to_stage,
    gray_to_rgb8,
    render_highlight,
    render_mosaic_highlights,
)
from sem_hunt.survey_map import Candidate
from sem_hunt.report import write_survey_report

# Default for defect-ID: Sonnet 5.5 (active, image_input, speed/intelligence).
# Refresh with ``list_vision_models`` / ``--list-models`` when Anthropic retires IDs.
_DEFAULT_MODEL = "claude-sonnet-5-5"

# SDK default read timeout is 10 minutes, retried twice. A stalled socket then
# looks like a hung burn. One locate call is capped here; the SDK still
# retries transient 429 / 5xx / timeouts up to VISION_MAX_RETRIES.
VISION_CONNECT_TIMEOUT_S = 10.0
VISION_READ_TIMEOUT_S = 120.0
VISION_WRITE_TIMEOUT_S = 30.0
VISION_POOL_TIMEOUT_S = 10.0
VISION_MAX_RETRIES = 2
_DEFAULT_MAX_EDGE = 1536
_REPO_ROOT = Path(__file__).resolve().parents[2]
_CHALLENGES_DIR = _REPO_ROOT / "docs" / "campaigns" / "challenges"
_DEFAULT_KEYS_MD = _REPO_ROOT / ".local" / "keys.md"
# Preference order among active image-capable models (best first for defect ID).
_VISION_MODEL_PREFERENCE = (
    "claude-sonnet-5-5",  # default: balanced vision + JSON
    "claude-sonnet-5",
    "claude-sonnet-4-6",
    "claude-haiku-5-5",  # cheap tile sweeps
    "claude-opus-5-5",  # hard / ambiguous cases
    "claude-fable-5-2",  # long-horizon reasoning
)
_GENERIC_CONTAMINANT = (
    "Look for loose particles, beads, splatters, or other compact contaminants "
    "sitting on or above patterned MEMS / ASIC features. Ignore regular die "
    "geometry (pads, tracks, etched windows) unless something clearly foreign "
    "is attached."
)


def parse_anthropic_key_from_keys_md(path: Path | str) -> str | None:
    """Extract Claude API key from a local keys.md note (never log the value)."""
    p = Path(path)
    if not p.is_file():
        return None
    lines = p.read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if "claude api key" not in line.lower():
            continue
        # Same-line ``Claude API Key: sk-ant-...`` or next non-empty line.
        after = line.split(":", 1)
        if len(after) == 2 and after[1].strip().startswith("sk-"):
            return after[1].strip()
        for j in range(i + 1, len(lines)):
            cand = lines[j].strip()
            if not cand:
                continue
            if cand.lower().startswith("claude") or cand.endswith(":"):
                break
            if cand.startswith("sk-") or len(cand) > 20:
                return cand
        break
    return None


def resolve_anthropic_api_key(
    api_key: str | None = None,
    *,
    keys_md: Path | str | None = None,
    load_env: bool = True,
) -> str | None:
    """Resolve Anthropic key: arg → env → ``.env`` → ``.local/keys.md``."""
    if api_key:
        return api_key.strip() or None
    existing = os.environ.get("ANTHROPIC_API_KEY")
    if existing and existing.strip():
        return existing.strip()
    if load_env:
        from sem_hunt.backends.twin import load_dotenv

        load_dotenv()
        existing = os.environ.get("ANTHROPIC_API_KEY")
        if existing and existing.strip():
            return existing.strip()
    path = Path(keys_md) if keys_md is not None else _DEFAULT_KEYS_MD
    parsed = parse_anthropic_key_from_keys_md(path)
    if parsed:
        # Populate env for downstream callers without re-parsing.
        os.environ.setdefault("ANTHROPIC_API_KEY", parsed)
        return parsed
    return None


def usage_from_message(msg: Any) -> dict[str, int]:
    """Pull token counts from an Anthropic Messages response (best-effort)."""
    usage = getattr(msg, "usage", None)
    if usage is None:
        return {}
    out: dict[str, int] = {}
    for name in (
        "input_tokens",
        "output_tokens",
        "cache_creation_input_tokens",
        "cache_read_input_tokens",
    ):
        val = getattr(usage, name, None)
        if val is None and isinstance(usage, dict):
            val = usage.get(name)
        if val is not None:
            out[name] = int(val)
    if "input_tokens" in out or "output_tokens" in out:
        out["total_tokens"] = int(out.get("input_tokens", 0)) + int(
            out.get("output_tokens", 0)
        )
    return out


def add_usage(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    """Sum two usage dicts (integer fields only)."""
    keys = set(a) | set(b)
    merged = {k: int(a.get(k, 0)) + int(b.get(k, 0)) for k in keys}
    if "input_tokens" in merged or "output_tokens" in merged:
        merged["total_tokens"] = int(merged.get("input_tokens", 0)) + int(
            merged.get("output_tokens", 0)
        )
    return merged


_OBJECT_CLASSES = frozenset(
    {"particle", "gap_particle", "geometry", "elongated", "other"}
)
_MORPHOLOGIES = frozenset({"compact", "elongated", "unknown"})


def _normalize_object_class(value: Any) -> str:
    text = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if text in _OBJECT_CLASSES:
        return text
    return ""


def _normalize_morphology(value: Any) -> str:
    text = str(value or "").strip().lower()
    if text in _MORPHOLOGIES:
        return text
    return ""


def _normalize_optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "yes", "1"}:
        return True
    if text in {"false", "no", "0"}:
        return False
    return None


@dataclass(frozen=True)
class VisionHit:
    """One model-reported contaminant in original image pixels."""

    u: float
    v: float
    radius_px: float
    label: str
    confidence: float
    note: str = ""
    object_class: str = ""
    morphology: str = ""
    on_geometry: bool | None = None
    keep: bool | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    def as_blob(self) -> Blob:
        return Blob(
            u=self.u,
            v=self.v,
            radius_px=self.radius_px,
            area=int(max(1.0, 3.14159 * self.radius_px**2)),
            circularity=1.0,
            score=float(self.confidence),
            kind=self.label or "contaminant",
        )


def load_challenge_briefing(
    challenge_id: str,
    *,
    challenges_dir: Path | None = None,
) -> str:
    """Load markdown briefing text for a challenge id (or generic template)."""
    cid = str(challenge_id).strip()
    if cid in {"generic", "sandbox", "contaminant"}:
        return _GENERIC_CONTAMINANT
    root = Path(challenges_dir) if challenges_dir else _CHALLENGES_DIR
    path = root / f"{cid}.md"
    if not path.is_file():
        # Soft fallback: particle-find text + generic cue.
        fallback = root / "try-hunt-particle-find.md"
        if fallback.is_file():
            return (
                fallback.read_text(encoding="utf-8")
                + "\n\n---\nSandbox note:\n"
                + _GENERIC_CONTAMINANT
            )
        return _GENERIC_CONTAMINANT
    return path.read_text(encoding="utf-8")


def build_vision_prompts(
    briefing: str,
    *,
    tile_meta: dict[str, Any] | None = None,
    detectors: list[str] | None = None,
    task_id: str = "generic",
    cue_variant: str | None = None,
) -> tuple[str, str]:
    """Return (system, user) prompts requesting JSON-only detections.

    Delegates to ``sem_hunt.vision_prompts`` (locate-prompt-v2 contract).
    """
    from sem_hunt.vision_prompts import build_locate_prompts_from_tile_meta

    bundle = build_locate_prompts_from_tile_meta(
        briefing,
        tile_meta=tile_meta,
        detectors=detectors,
        task_id=task_id,
        cue_variant=cue_variant,
    )
    return bundle.system, bundle.user


def load_gray_image(path: Path | str) -> np.ndarray:
    """Load a SEM frame as 2-D array (first channel if RGB)."""
    gray = np.asarray(Image.open(path))
    if gray.ndim == 3:
        gray = gray[..., 0]
    return gray


def prepare_gray_for_vision(
    gray: np.ndarray,
    *,
    max_edge: int = _DEFAULT_MAX_EDGE,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Package a prepared (preferably median-stacked) gray frame for the API.

    Callers should denoise first via ``imaging.combine_stack`` / ``acquire_stack``
    (DC-001). Passing a raw single acquire is allowed but discouraged.
    """
    return package_tile_rgb8(gray, max_edge=max_edge)


def list_vision_models(
    *,
    api_key: str | None = None,
    active_only: bool = True,
) -> list[dict[str, Any]]:
    """Query Anthropic ``/v1/models``; return image-capable models ranked for defect ID."""
    key = resolve_anthropic_api_key(api_key)
    if not key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY missing (set in local .env or .local/keys.md; never commit)"
        )
    client = make_anthropic_client(key)
    page = client.models.list()
    rows: list[dict[str, Any]] = []
    for m in page.data:
        caps = getattr(m, "capabilities", None)
        img = getattr(caps, "image_input", None) if caps is not None else None
        img_ok = bool(getattr(img, "supported", False)) if img is not None else False
        if not img_ok and isinstance(caps, dict):
            img_ok = bool((caps.get("image_input") or {}).get("supported"))
        if not img_ok:
            continue
        life = getattr(m, "lifecycle", None) or ""
        if active_only and life and life != "active":
            continue
        mid = str(getattr(m, "id", ""))
        pref = len(_VISION_MODEL_PREFERENCE)
        if mid in _VISION_MODEL_PREFERENCE:
            pref = _VISION_MODEL_PREFERENCE.index(mid)
        rows.append(
            {
                "id": mid,
                "display_name": getattr(m, "display_name", None),
                "lifecycle": life or None,
                "line": getattr(m, "line", None),
                "image_input": True,
                "preference_rank": pref,
                "recommended_default": mid == _DEFAULT_MODEL,
                "role": (
                    "default defect-ID"
                    if mid == "claude-sonnet-5-5"
                    else "cheap tile sweep"
                    if "haiku" in mid
                    else "hard / ambiguous"
                    if "opus" in mid or "fable" in mid
                    else "fallback"
                ),
            }
        )
    rows.sort(key=lambda r: (int(r["preference_rank"]), str(r["id"])))
    return rows


def parse_vision_json(text: str) -> list[VisionHit]:
    """Parse model JSON into VisionHit list (tolerates fences / trailing junk)."""
    raw = (text or "").strip()
    if not raw:
        return []
    # Strip ```json ... ``` if the model ignored instructions.
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw, re.IGNORECASE)
    if fence:
        raw = fence.group(1).strip()
    # Isolate first {...} object.
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        return []
    raw = raw[start : end + 1]
    data = json.loads(raw)
    items = data.get("detections") if isinstance(data, dict) else data
    if not isinstance(items, list):
        return []
    hits: list[VisionHit] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            hits.append(
                VisionHit(
                    u=float(it["u"]),
                    v=float(it["v"]),
                    radius_px=float(it.get("radius_px") or it.get("r") or 8.0),
                    label=str(it.get("label") or "contaminant"),
                    confidence=float(it.get("confidence") or 0.5),
                    note=str(it.get("note") or "")[:200],
                    object_class=_normalize_object_class(it.get("object_class")),
                    morphology=_normalize_morphology(it.get("morphology")),
                    on_geometry=_normalize_optional_bool(it.get("on_geometry")),
                    keep=_normalize_optional_bool(it.get("keep")),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return hits


def scale_hits_to_full(
    hits: list[VisionHit],
    *,
    scale_u: float,
    scale_v: float,
) -> list[VisionHit]:
    """Map detections from (possibly downscaled) view back to full tile pixels."""
    su = float(scale_u) if scale_u else 1.0
    sv = float(scale_v) if scale_v else 1.0
    out: list[VisionHit] = []
    for h in hits:
        scale_r = (su + sv) / 2.0
        out.append(
            VisionHit(
                u=h.u * su,
                v=h.v * sv,
                radius_px=h.radius_px * scale_r,
                label=h.label,
                confidence=h.confidence,
                note=h.note,
                object_class=h.object_class,
                morphology=h.morphology,
                on_geometry=h.on_geometry,
                keep=h.keep,
            )
        )
    return out


def pixel_to_stage(
    u: float,
    v: float,
    *,
    stage_x: float,
    stage_y: float,
    pixel: float,
    width: int,
    height: int,
) -> tuple[float, float]:
    """Twin geometry: image left/top ↔ +stage X/Y (§2.4 instrument-usage-guide)."""
    from sem_hunt.geometry import pixel_to_stage as _pixel_to_stage

    return _pixel_to_stage(
        u,
        v,
        stage_x=stage_x,
        stage_y=stage_y,
        pixel=pixel,
        width=width,
        height=height,
    )


def falsecolor_etd_bse(etd: np.ndarray, bse: np.ndarray) -> np.ndarray:
    """One RGB image on the ETD grid: R = ETD, G = BSE, B = 0.

    Each channel uses the same 1–99.5 percentile stretch as ``gray_to_rgb8``.
    Refuses unequal shapes so ``u``/``v`` stay on one pixel grid.
    """
    etd_g = _as_gray2d(etd)
    bse_g = _as_gray2d(bse)
    if etd_g.shape != bse_g.shape:
        raise ValueError(
            f"ETD and BSE shapes differ: {etd_g.shape} vs {bse_g.shape}"
        )
    red = gray_to_rgb8(etd_g)[..., 0]
    green = gray_to_rgb8(bse_g)[..., 0]
    blue = np.zeros_like(red)
    return np.stack([red, green, blue], axis=-1)


def _as_gray2d(image: np.ndarray) -> np.ndarray:
    arr = np.asarray(image)
    if arr.ndim == 3:
        arr = arr[..., 0]
    if arr.ndim != 2:
        raise ValueError(f"expected a 2-D SEM frame, got shape {arr.shape}")
    return arr


def downscale_rgb8(
    rgb: np.ndarray,
    *,
    max_edge: int = _DEFAULT_MAX_EDGE,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Downscale an existing uint8 RGB image. Does not restretch channels.

    Returns (rgb8, meta) where meta includes scale_u/scale_v to map view→full.
    """
    full = np.asarray(rgb)
    if full.ndim != 3 or full.shape[2] != 3:
        raise ValueError(f"downscale_rgb8 expects HxWx3, got {full.shape}")
    if full.dtype != np.uint8:
        full = np.clip(full, 0, 255).astype(np.uint8)
    h, w = int(full.shape[0]), int(full.shape[1])
    meta: dict[str, Any] = {
        "full_width": w,
        "full_height": h,
        "view_width": w,
        "view_height": h,
        "scale_u": 1.0,
        "scale_v": 1.0,
        "max_edge": int(max_edge),
    }
    edge = max(h, w)
    if max_edge > 0 and edge > max_edge:
        scale = max_edge / float(edge)
        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        view = np.asarray(
            Image.fromarray(full, mode="RGB").resize((nw, nh), Image.Resampling.BILINEAR)
        )
        meta["view_width"] = nw
        meta["view_height"] = nh
        meta["scale_u"] = w / float(nw)
        meta["scale_v"] = h / float(nh)
        return view, meta
    return full, meta


def package_tile_rgb8(
    gray: np.ndarray,
    *,
    max_edge: int = _DEFAULT_MAX_EDGE,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Stretch tile to uint8 RGB and optionally downscale for API cost.

    Returns (rgb8, meta) where meta includes scale_u/scale_v to map view→full.
    """
    return downscale_rgb8(gray_to_rgb8(gray), max_edge=max_edge)


def rgb8_to_png_b64(rgb: np.ndarray) -> str:
    buf = io.BytesIO()
    Image.fromarray(np.asarray(rgb, dtype=np.uint8), mode="RGB").save(buf, format="PNG")
    return base64.standard_b64encode(buf.getvalue()).decode("ascii")


def make_anthropic_client(api_key: str) -> Any:
    """Anthropic client with a bounded read timeout.

    The SDK default is 10 minutes per attempt. A dead connection then sits in
    ``poll`` long enough to look like a hung hunt. Connect fails in
    ``VISION_CONNECT_TIMEOUT_S``; a read dies at ``VISION_READ_TIMEOUT_S``.
    ``max_retries`` stays the SDK default (2) so a blip is repeated and a
    black hole is not.
    """
    try:
        import anthropic
        import httpx2
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "anthropic package not installed; run: uv sync --group vision"
        ) from exc

    # The SDK rejects ``httpx.Timeout``; it ships ``httpx2``.
    timeout = httpx2.Timeout(
        connect=VISION_CONNECT_TIMEOUT_S,
        read=VISION_READ_TIMEOUT_S,
        write=VISION_WRITE_TIMEOUT_S,
        pool=VISION_POOL_TIMEOUT_S,
    )
    return anthropic.Anthropic(
        api_key=api_key,
        timeout=timeout,
        max_retries=VISION_MAX_RETRIES,
    )


def _vision_failure_label(exc: BaseException) -> str:
    """Type and HTTP status only. Never the message body (it can echo request data)."""
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    if status is None:
        return name
    return f"{name} status={status}"


def call_anthropic_messages(
    client: Any,
    *,
    kind: str,
    model: str,
    **kwargs: Any,
) -> Any:
    """``messages.create`` with a flushed start line and a flushed outcome.

    The start line is written before the socket wait, so a redirected log
    shows that a vision call is in flight instead of going silent.
    """
    print(f"[vision] {kind} model={model} start", file=sys.stderr, flush=True)
    started = time.monotonic()
    try:
        msg = client.messages.create(model=model, **kwargs)
    except Exception as exc:
        elapsed = time.monotonic() - started
        print(
            f"[vision] {kind} model={model} failed after {elapsed:.0f} s: "
            f"{_vision_failure_label(exc)}",
            file=sys.stderr,
            flush=True,
        )
        raise
    elapsed = time.monotonic() - started
    print(
        f"[vision] {kind} model={model} ok in {elapsed:.0f} s",
        file=sys.stderr,
        flush=True,
    )
    return msg


def call_anthropic_vision(
    *,
    system: str,
    user: str,
    image_b64: str | None = None,
    images: list[tuple[str, str]] | None = None,
    model: str = _DEFAULT_MODEL,
    api_key: str | None = None,
    max_tokens: int = 1024,
) -> tuple[str, dict[str, int]]:
    """One Messages API call with one or more PNG images.

    ``images`` is a list of ``(label, b64)`` pairs (e.g. ETD then BSE).
    ``image_b64`` alone is the single-image shorthand.

    Returns ``(text, usage)`` where usage has ``input_tokens`` / ``output_tokens``
    (and optional cache fields). Never logs the API key.
    """
    key = resolve_anthropic_api_key(api_key)
    if not key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY missing (set in local .env or .local/keys.md; never commit)"
        )
    labeled: list[tuple[str, str]] = []
    if images:
        labeled.extend(images)
    elif image_b64:
        labeled.append(("", image_b64))
    else:
        raise ValueError("call_anthropic_vision requires image_b64 or images")

    content: list[dict[str, Any]] = []
    for label, b64 in labeled:
        if label:
            content.append({"type": "text", "text": f"[{label} view]"})
        content.append(
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/png",
                    "data": b64,
                },
            }
        )
    content.append({"type": "text", "text": user})

    client = make_anthropic_client(key)
    msg = call_anthropic_messages(
        client,
        kind="locate",
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": content}],
    )
    parts: list[str] = []
    for block in msg.content:
        text = getattr(block, "text", None)
        if text:
            parts.append(str(text))
    return "\n".join(parts), usage_from_message(msg)


def _package_view(
    image: np.ndarray,
    *,
    max_edge: int,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Gray frames are stretched; RGB frames are only downscaled."""
    arr = np.asarray(image)
    if arr.ndim == 2 or (arr.ndim == 3 and arr.shape[2] == 1):
        gray = arr[..., 0] if arr.ndim == 3 else arr
        return package_tile_rgb8(gray, max_edge=max_edge)
    if arr.ndim == 3 and arr.shape[2] == 3:
        return downscale_rgb8(arr, max_edge=max_edge)
    raise ValueError(f"expected gray or RGB view, got shape {arr.shape}")


def locate_views(
    views: list[tuple[str, np.ndarray]],
    spec: Any,
    *,
    model: str = _DEFAULT_MODEL,
    api_key: str | None = None,
    max_edge: int = _DEFAULT_MAX_EDGE,
) -> tuple[list[VisionHit], dict[str, int], str]:
    """One locate call. The first view is the coordinate grid.

    A 2-D view is percentile-stretched to gray RGB. A 3-channel view is sent
    as-is (false-color), without ``gray_to_rgb8``. Extra views are additional
    labeled PNGs in the same Messages call (dual-PNG).
    """
    from sem_hunt.vision_prompts import LocatePromptSpec, build_locate_prompts

    if not views:
        raise ValueError("locate_views needs at least one image")
    if not isinstance(spec, LocatePromptSpec):
        raise TypeError("locate_views spec must be a LocatePromptSpec")

    packaged: list[tuple[str, np.ndarray, dict[str, Any]]] = []
    for label, image in views:
        rgb, meta = _package_view(image, max_edge=max_edge)
        packaged.append((label, rgb, meta))
    primary_meta = packaged[0][2]
    spec_view = LocatePromptSpec(
        task_id=spec.task_id,
        cue_variant=spec.cue_variant,
        briefing=spec.briefing,
        width_px=int(primary_meta["view_width"]),
        height_px=int(primary_meta["view_height"]),
        detectors=spec.detectors,
        mag=spec.mag,
        hfw_m=spec.hfw_m,
        pixel_m=spec.pixel_m,
        stage_x_m=spec.stage_x_m,
        stage_y_m=spec.stage_y_m,
        extra_notes=spec.extra_notes,
        fusion=spec.fusion,
    )
    bundle = build_locate_prompts(spec_view)
    images = [(label, rgb8_to_png_b64(rgb)) for label, rgb, _ in packaged]
    text, usage = call_anthropic_vision(
        system=bundle.system,
        user=bundle.user,
        images=images,
        model=model,
        api_key=api_key,
    )
    hits_view = parse_vision_json(text)
    hits = scale_hits_to_full(
        hits_view,
        scale_u=float(primary_meta["scale_u"]),
        scale_v=float(primary_meta["scale_v"]),
    )
    return hits, usage, text


def _save_rgb(path: Path, rgb: np.ndarray) -> None:
    Image.fromarray(np.asarray(rgb, dtype=np.uint8), mode="RGB").save(path)


def _gallery_html(
    run_name: str,
    challenge_id: str,
    entries: list[dict[str, Any]],
    n_hits: int,
    *,
    mosaic_name: str | None = "mosaic_highlight.png",
) -> str:
    mosaic_block = ""
    if mosaic_name:
        mosaic_block = (
            f'<section class="mosaic"><h2>Full mosaic</h2>'
            f'<a href="{mosaic_name}"><img src="{mosaic_name}" '
            f'alt="mosaic with vision hits"/></a></section>'
        )
    cards = []
    for e in entries:
        cards.append(
            f'<figure><a href="{e["highlight"]}"><img src="{e["highlight"]}" '
            f'alt="highlight {e["stem"]}"/></a>'
            f'<figcaption>{e["stem"]} · {e["n_hits"]} hit(s) · '
            f'mag={e.get("mag", "?")}</figcaption></figure>'
        )
    body = "\n".join(cards) if cards else "<p>No vision hits.</p>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/>
<title>Vision detect — {run_name}</title>
<style>
  body {{ margin: 1rem; background: #0e1014; color: #eceff3;
    font-family: ui-sans-serif, system-ui, sans-serif; }}
  h1 {{ font-size: 1.1rem; }} h2 {{ font-size: 0.85rem; color: #8b939e;
    text-transform: uppercase; letter-spacing: 0.04em; }}
  .meta {{ color: #8b939e; font-size: 0.85rem; }}
  .legend span {{ display: inline-block; width: 0.85rem; height: 0.85rem;
    border-radius: 2px; vertical-align: middle; margin-right: 0.25rem; }}
  .mag {{ background: #ff40dc; }} .yel {{ background: #ffe628; }}
  .mosaic {{ margin: 1rem 0 1.5rem; background: #171a21; border: 1px solid #2a303c;
    border-radius: 6px; padding: 0.5rem; }}
  .mosaic img {{ width: 100%; max-width: 1100px; height: auto;
    image-rendering: pixelated; background: #000; display: block; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: 0.75rem; margin-top: 0.5rem; }}
  figure {{ margin: 0; background: #171a21; border: 1px solid #2a303c;
    border-radius: 6px; padding: 0.4rem; }}
  .grid img {{ width: 100%; height: auto; image-rendering: pixelated; background: #000; }}
  figcaption {{ font-size: 0.72rem; color: #8b939e; margin-top: 0.3rem;
    font-family: ui-monospace, monospace; }}
</style></head><body>
<h1>Vision detect — {run_name}</h1>
<p class="meta">challenge={challenge_id} · {n_hits} hit(s) across {len(entries)} tile(s)</p>
<p class="legend meta"><span class="mag"></span>magenta fill ·
<span class="yel"></span>yellow contour · classical detect is not truth</p>
{mosaic_block}
<h2>Vision tiles</h2>
<div class="grid">
{body}
</div>
</body></html>
"""


def run_vision_detect(
    run_dir: Path | str,
    *,
    challenge_id: str = "try-hunt-particle-find",
    phase: str = "hires",
    max_tiles: int = 16,
    max_edge: int = _DEFAULT_MAX_EDGE,
    model: str = _DEFAULT_MODEL,
    out_subdir: str = "vision",
    update_map: bool = True,
    dry_run: bool = False,
    fake_hits: list[VisionHit] | None = None,
    challenges_dir: Path | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """Score up to ``max_tiles`` mosaic tiles with vision; write ``vision/`` artifacts."""
    run_dir = Path(run_dir)
    map_path = run_dir / "map.json"
    data = json.loads(map_path.read_text(encoding="utf-8"))
    tiles = [t for t in (data.get("tiles") or []) if t.get("phase") == phase]
    if not tiles:
        tiles = list(data.get("tiles") or [])
    tiles = tiles[: max(0, int(max_tiles))]

    briefing = load_challenge_briefing(challenge_id, challenges_dir=challenges_dir)
    out_dir = run_dir / out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_path = out_dir / "raw_responses.jsonl"

    all_hits: list[dict[str, Any]] = []
    gallery_entries: list[dict[str, Any]] = []
    usage_total: dict[str, int] = {}
    n_scored = 0

    with raw_path.open("w", encoding="utf-8") as raw_f:
        for t in tiles:
            path = run_dir / str(t.get("path") or "")
            if not path.is_file():
                continue
            gray = np.asarray(Image.open(path))
            if gray.ndim == 3:
                gray = gray[..., 0]
            view, pkg = package_tile_rgb8(gray, max_edge=max_edge)
            tile_meta = {
                **t,
                "shape": [pkg["view_height"], pkg["view_width"]],
                "width": pkg["view_width"],
                "height": pkg["view_height"],
            }
            system, user = build_vision_prompts(briefing, tile_meta=tile_meta)

            tile_usage: dict[str, int] = {}
            if dry_run:
                raw_text = json.dumps(
                    {
                        "detections": [
                            asdict(h) for h in (fake_hits or [])
                        ]
                    }
                )
                model_used = "dry-run"
            else:
                b64 = rgb8_to_png_b64(view)
                raw_text, tile_usage = call_anthropic_vision(
                    system=system,
                    user=user,
                    image_b64=b64,
                    model=model,
                    api_key=api_key,
                )
                model_used = model
                usage_total = add_usage(usage_total, tile_usage)
            n_scored += 1

            raw_f.write(
                json.dumps(
                    {
                        "tile_index": t.get("index"),
                        "path": t.get("path"),
                        "model": model_used,
                        "pkg": pkg,
                        "response": raw_text,
                        "usage": tile_usage,
                    },
                    default=str,
                )
                + "\n"
            )

            view_hits = parse_vision_json(raw_text)
            full_hits = scale_hits_to_full(
                view_hits,
                scale_u=float(pkg["scale_u"]),
                scale_v=float(pkg["scale_v"]),
            )
            # Stage map uses full-resolution tile geometry.
            full_tile = dict(t)
            full_tile["shape"] = [int(gray.shape[0]), int(gray.shape[1])]
            blobs = [h.as_blob() for h in full_hits]
            staged = blobs_to_stage(full_tile, blobs)
            for h, s in zip(full_hits, staged):
                s["label"] = f"vision:{h.label}"
                s["confidence"] = h.confidence
                s["note"] = h.note
                s["kind"] = h.label
                s["score"] = float(h.confidence)
            all_hits.extend(staged)

            if not full_hits:
                continue
            stem = f"t{int(t.get('index') or 0):04d}"
            high_name = f"{stem}_highlight.png"
            _save_rgb(out_dir / high_name, render_highlight(gray, blobs))
            gallery_entries.append(
                {
                    "stem": stem,
                    "highlight": high_name,
                    "n_hits": len(full_hits),
                    "mag": t.get("mag"),
                }
            )

    all_hits.sort(key=lambda h: float(h.get("confidence") or h.get("score") or 0.0), reverse=True)
    candidates_path = out_dir / "candidates.json"
    candidates_path.write_text(
        json.dumps(
            {
                "run": run_dir.name,
                "phase": phase,
                "challenge": challenge_id,
                "model": model if not dry_run else "dry-run",
                "n_hits": len(all_hits),
                "max_tiles": max_tiles,
                "max_edge": max_edge,
                "usage": usage_total,
                "hits": all_hits,
            },
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )

    mosaic_name: str | None = None
    overview_meta = data.get("overview_meta") or {}
    overview_path = run_dir / "overview.png"
    if overview_meta.get("mode") == "stage_stitch" and overview_path.is_file() and all_hits:
        ov = np.asarray(Image.open(overview_path))
        if ov.ndim == 2:
            ov_rgb = gray_to_rgb8(ov)
        elif ov.shape[-1] == 4:
            ov_rgb = ov[..., :3]
        else:
            ov_rgb = ov
        mosaic_rgb = render_mosaic_highlights(ov_rgb, overview_meta, all_hits)
        mosaic_name = "mosaic_highlight.png"
        _save_rgb(out_dir / mosaic_name, mosaic_rgb)

    gallery_path = out_dir / "gallery.html"
    gallery_path.write_text(
        _gallery_html(
            run_dir.name,
            challenge_id,
            gallery_entries,
            len(all_hits),
            mosaic_name=mosaic_name,
        ),
        encoding="utf-8",
    )

    if update_map:
        # Keep non-vision candidates; replace prior vision:* with fresh hits.
        prior = [
            c
            for c in (data.get("candidates") or [])
            if not str(c.get("label") or "").startswith("vision:")
        ]
        vision_cands = [
            Candidate(
                stage_x=float(h["stage_x"]),
                stage_y=float(h["stage_y"]),
                score=float(h.get("confidence") or h.get("score") or 0.0),
                label=str(h.get("label") or "vision:contaminant"),
                tile_index=h.get("tile_index"),
                tile_path=h.get("tile_path"),
                note=json.dumps(
                    {
                        "radius_m": h.get("radius_m"),
                        "radius_px": h.get("radius_px"),
                        "confidence": h.get("confidence"),
                        "note": h.get("note"),
                    },
                    default=str,
                )[:200],
            ).as_dict()
            for h in all_hits
        ]
        data["candidates"] = prior + vision_cands
        notes = list(data.get("notes") or [])
        notes.append(
            f"vision detect: {len(all_hits)} hit(s) challenge={challenge_id} "
            f"phase={phase} model={'dry-run' if dry_run else model}"
        )
        data["notes"] = notes
        map_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        try:
            write_survey_report(run_dir)
        except Exception:  # noqa: BLE001
            pass

    return {
        "ok": True,
        "out": str(out_dir),
        "n_hits": len(all_hits),
        "n_tiles_scored": n_scored,
        "challenge": challenge_id,
        "gallery": str(gallery_path),
        "candidates": str(candidates_path),
        "usage": usage_total,
        "dry_run": bool(dry_run),
    }


def run_vision_image_probe(
    image_path: Path | str | None = None,
    *,
    etd_path: Path | str | None = None,
    bse_path: Path | str | None = None,
    challenge_id: str = "try-hunt-particle-find",
    max_edge: int = _DEFAULT_MAX_EDGE,
    model: str = _DEFAULT_MODEL,
    out_dir: Path | str | None = None,
    dry_run: bool = False,
    fake_hits: list[VisionHit] | None = None,
    challenges_dir: Path | None = None,
    api_key: str | None = None,
    prepared: bool = False,
) -> dict[str, Any]:
    """One-shot defect ID on prepared PNG(s); write probe artifacts + token usage.

    Prefer median-stacked frames (DC-001). When both ETD and BSE are available,
    pass ``etd_path`` and ``bse_path`` so the model sees topography and Z contrast.
    ``image_path`` is the single-view shorthand (label unknown).
    """
    views: list[tuple[str, Path]] = []
    if etd_path is not None:
        views.append(("ETD", Path(etd_path)))
    if bse_path is not None:
        views.append(("BSE", Path(bse_path)))
    if not views and image_path is not None:
        views.append(("", Path(image_path)))
    if not views:
        raise ValueError("run_vision_image_probe needs image_path and/or etd_path/bse_path")

    for label, path in views:
        if not path.is_file():
            raise FileNotFoundError(f"image not found ({label or 'image'}): {path}")

    primary_path = views[0][1]
    primary_gray = load_gray_image(primary_path)
    view_rgb, pkg = prepare_gray_for_vision(primary_gray, max_edge=max_edge)
    packaged: list[tuple[str, np.ndarray, dict[str, Any]]] = [
        (views[0][0] or "PRIMARY", view_rgb, pkg)
    ]
    for label, path in views[1:]:
        g = load_gray_image(path)
        rgb, meta = prepare_gray_for_vision(g, max_edge=max_edge)
        packaged.append((label, rgb, meta))

    detectors = [lab for lab, _, _ in packaged if lab and lab != "PRIMARY"]
    tile_meta = {
        "shape": [pkg["view_height"], pkg["view_width"]],
        "width": pkg["view_width"],
        "height": pkg["view_height"],
        "path": str(primary_path),
        "detectors": detectors or None,
        "prepared": bool(prepared),
    }
    briefing = load_challenge_briefing(challenge_id, challenges_dir=challenges_dir)
    system, user = build_vision_prompts(
        briefing, tile_meta=tile_meta, detectors=detectors or None
    )

    usage: dict[str, int] = {}
    if dry_run:
        raw_text = json.dumps(
            {"detections": [asdict(h) for h in (fake_hits or [])]}
        )
        model_used = "dry-run"
    else:
        images = [(lab, rgb8_to_png_b64(rgb)) for lab, rgb, _ in packaged]
        raw_text, usage = call_anthropic_vision(
            system=system,
            user=user,
            images=images,
            model=model,
            api_key=api_key,
        )
        model_used = model

    view_hits = parse_vision_json(raw_text)
    full_hits = scale_hits_to_full(
        view_hits,
        scale_u=float(pkg["scale_u"]),
        scale_v=float(pkg["scale_v"]),
    )

    stem_bits = [p.stem for _, p in views]
    stem = "+".join(stem_bits[:2]) if len(stem_bits) > 1 else stem_bits[0]
    if out_dir is None:
        out_dir = _REPO_ROOT / "traces" / f"vision-probe-{stem}"
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    image_paths = {lab or "image": str(p) for lab, p in views}
    (out_dir / "raw_response.json").write_text(
        json.dumps(
            {
                "images": image_paths,
                "model": model_used,
                "challenge": challenge_id,
                "pkg": pkg,
                "prepared": bool(prepared),
                "response": raw_text,
                "usage": usage,
            },
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    detections = [h.as_dict() for h in full_hits]
    result = {
        "ok": True,
        "images": image_paths,
        "image": str(primary_path),
        "out": str(out_dir),
        "challenge": challenge_id,
        "model": model_used,
        "n_hits": len(full_hits),
        "detections": detections,
        "usage": usage,
        "dry_run": bool(dry_run),
        "prepared": bool(prepared),
        "pkg": pkg,
    }
    (out_dir / "probe.json").write_text(
        json.dumps(result, indent=2, default=str),
        encoding="utf-8",
    )
    if full_hits:
        blobs = [h.as_blob() for h in full_hits]
        _save_rgb(out_dir / "highlight.png", render_highlight(primary_gray, blobs))
        result["highlight"] = str(out_dir / "highlight.png")
    return result


def _clamp_step(step: float, size: int) -> float:
    lo = max(1.0, 0.2 * float(size))
    hi = float(size) - 1.0
    return float(min(hi, max(lo, step)))


def _uniform_step_px(values: list[float], pixel_m: float) -> float | None:
    uniq = sorted({round(v, 12) for v in values})
    if len(uniq) < 2 or pixel_m <= 0:
        return None
    gaps = [abs(b - a) for a, b in zip(uniq, uniq[1:])]
    return float(np.median(gaps) / pixel_m)


def _neighbor(
    tiles: list[dict[str, Any]],
    origin: dict[str, Any],
    *,
    axis: str,
) -> dict[str, Any] | None:
    """Image-right (lower stage X) or image-down (lower stage Y) neighbour."""
    ox, oy = float(origin["stage_x"]), float(origin["stage_y"])
    best: dict[str, Any] | None = None
    best_key: tuple[float, float] | None = None
    for tile in tiles:
        if tile is origin:
            continue
        dx = float(tile["stage_x"]) - ox
        dy = float(tile["stage_y"]) - oy
        if axis == "right" and dx >= -1e-9:
            continue
        if axis == "down" and dy >= -1e-9:
            continue
        cross = abs(dy) if axis == "right" else abs(dx)
        along = abs(dx) if axis == "right" else abs(dy)
        key = (cross, along)
        if best_key is None or key < best_key:
            best, best_key = tile, key
    return best


def _sheet_rgb(
    images: list[np.ndarray],
    positions: list[tuple[float, float]],
    *,
    thumb: int = 120,
) -> np.ndarray:
    """Abutted contact sheet in SEM order, so the model can see the broken seams."""
    from PIL import ImageDraw

    xs = sorted({round(p[0], 12) for p in positions}, reverse=True)
    ys = sorted({round(p[1], 12) for p in positions}, reverse=True)
    xi = {x: i for i, x in enumerate(xs)}
    yi = {y: i for i, y in enumerate(ys)}
    cell = int(thumb)
    canvas = Image.new("RGB", (len(xs) * cell, len(ys) * cell), (0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    for img, (x, y) in zip(images, positions):
        rgb, _meta = package_tile_rgb8(np.asarray(img), max_edge=cell)
        small = Image.fromarray(rgb, mode="RGB").resize((cell, cell), Image.Resampling.BILINEAR)
        c, r = xi[round(x, 12)], yi[round(y, 12)]
        canvas.paste(small, (c * cell, r * cell))
        draw.text((c * cell + 2, r * cell + 2), f"{c},{r}", fill=(255, 64, 64))
    return np.asarray(canvas)


def stitch_overview_with_vision(
    run_dir: Path | str,
    *,
    model: str = _DEFAULT_MODEL,
    max_dim: int = 1400,
    caller: Any | None = None,
) -> dict[str, Any]:
    """Ask the vision model for the tile overlap and write one continuous overview.

    ``caller`` replaces ``call_anthropic_vision`` in tests. The contact sheet is
    kept as ``overview_contact.png``. ``overview.png`` becomes the stitch.
    """
    from sem_hunt.imaging import save_png16
    from sem_hunt.survey_map import composite_overlapping_grid
    from sem_hunt.vision_prompts import build_stitch_prompts, parse_stitch_json

    run_dir = Path(run_dir)
    if run_dir.is_file():
        run_dir = run_dir.parent
    data = json.loads((run_dir / "map.json").read_text(encoding="utf-8"))
    tiles = [
        t
        for t in (data.get("tiles") or [])
        if t.get("phase") in (None, "overview") and t.get("path")
    ]
    images: list[np.ndarray] = []
    positions: list[tuple[float, float]] = []
    kept: list[dict[str, Any]] = []
    for tile in tiles:
        path = run_dir / str(tile["path"])
        if not path.is_file():
            continue
        images.append(np.asarray(Image.open(path)))
        positions.append((float(tile["stage_x"]), float(tile["stage_y"])))
        kept.append(tile)
    if len(kept) < 2:
        raise RuntimeError(f"need at least two overview tiles in {run_dir}")

    origin = min(kept, key=lambda t: abs(float(t["stage_x"])) + abs(float(t["stage_y"])))
    right = _neighbor(kept, origin, axis="right")
    down = _neighbor(kept, origin, axis="down")
    pixel = float(origin.get("pixel") or 0.0)
    geom_u = _uniform_step_px([p[0] for p in positions], pixel)
    geom_v = _uniform_step_px([p[1] for p in positions], pixel)
    tile_h, tile_w = int(images[0].shape[0]), int(images[0].shape[1])
    system, user = build_stitch_prompts(
        width_px=tile_w,
        height_px=tile_h,
        geom_step_u=geom_u,
        geom_step_v=geom_v,
    )
    labeled: list[tuple[str, str]] = [
        ("contact sheet, tiles abutted", rgb8_to_png_b64(_sheet_rgb(images, positions)))
    ]

    preview_scale: float | None = None

    def _add(label: str, tile: dict[str, Any] | None) -> None:
        nonlocal preview_scale
        if tile is None:
            return
        arr = np.asarray(Image.open(run_dir / str(tile["path"])))
        rgb, meta_view = package_tile_rgb8(arr, max_edge=768)
        if preview_scale is None:
            preview_scale = float(meta_view.get("scale_u") or 1.0)
        labeled.append((label, rgb8_to_png_b64(rgb)))

    _add("origin field", origin)
    _add("image-right neighbour", right)
    _add("neighbour below", down)
    if preview_scale and preview_scale > 1.01:
        user += (
            f"\nNeighbour previews are smaller than the tile. "
            f"Multiply a shift measured on a preview by {preview_scale:.3f} "
            f"so step_u_px and step_v_px are in the full {tile_w} by {tile_h} grid."
        )
    invoke = caller or call_anthropic_vision
    text, usage = invoke(
        system=system,
        user=user,
        images=labeled,
        model=model,
        max_tokens=2048,
    )
    parsed = parse_stitch_json(text)
    step_u = _clamp_step(float(parsed["step_u_px"]), tile_w)
    step_v = _clamp_step(float(parsed["step_v_px"]), tile_h)
    canvas, meta = composite_overlapping_grid(
        images,
        positions,
        step_u_px=step_u,
        step_v_px=step_v,
        max_dim=max_dim,
    )
    if canvas is None or meta is None:
        raise RuntimeError("stitch produced an empty canvas")
    contact = run_dir / "overview_contact.png"
    current = run_dir / "overview.png"
    if current.is_file() and not contact.is_file():
        contact.write_bytes(current.read_bytes())
    save_png16(current, canvas)
    meta = {
        **meta,
        "prompt_version": "stitch-prompt-v1",
        "model": model,
        "note": parsed["note"],
        "geom_step_u_px": geom_u,
        "geom_step_v_px": geom_v,
        "usage": usage,
    }
    data["overview_meta"] = meta
    (run_dir / "map.json").write_text(
        json.dumps(data, indent=2, default=str),
        encoding="utf-8",
    )
    (run_dir / "stitch.json").write_text(
        json.dumps({"text": text, "parsed": parsed, "meta": meta}, indent=2, default=str),
        encoding="utf-8",
    )
    return meta


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-vision-detect",
        description=(
            "Offline Anthropic vision scoring (challenge-conditioned). "
            "Mosaic --from-map, prepared --image / --etd+/--bse probe, "
            "or --list-models. Sandbox only."
        ),
    )
    src = p.add_mutually_exclusive_group(required=False)
    src.add_argument(
        "--from-map",
        type=Path,
        help="Survey run dir (or map.json) with hires tiles.",
    )
    src.add_argument(
        "--image",
        type=Path,
        help="Single prepared PNG for a one-shot defect-ID token probe.",
    )
    src.add_argument(
        "--list-models",
        action="store_true",
        help="List active Anthropic models with image_input (ranked for defect ID).",
    )
    src.add_argument(
        "--stitch-run",
        type=Path,
        default=None,
        help="Survey run dir. Vision supplies the tile overlap; writes overview.png.",
    )
    p.add_argument(
        "--etd",
        type=Path,
        default=None,
        help="Prepared ETD (topography) PNG; use with --bse for dual-detector probe.",
    )
    p.add_argument(
        "--bse",
        type=Path,
        default=None,
        help="Prepared BSE (Z-contrast) PNG; use with --etd for dual-detector probe.",
    )
    p.add_argument(
        "--prepared",
        action="store_true",
        help="Assert frames were median-stacked / denoised before upload (logged in probe.json).",
    )
    p.add_argument(
        "--challenge",
        default="try-hunt-particle-find",
        help="Challenge briefing id under docs/campaigns/challenges/.",
    )
    p.add_argument("--phase", default="hires")
    p.add_argument("--max-tiles", type=int, default=16)
    p.add_argument("--max-edge", type=int, default=_DEFAULT_MAX_EDGE)
    p.add_argument("--model", default=_DEFAULT_MODEL)
    p.add_argument("--out-subdir", default="vision")
    p.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="Probe output dir (default: traces/vision-probe-<stem>).",
    )
    p.add_argument("--no-update-map", action="store_true")
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Skip API; write empty detections (for plumbing tests).",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.stitch_run is not None:
        try:
            meta = stitch_overview_with_vision(
                args.stitch_run,
                model=str(args.model),
            )
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": str(exc)}, default=str), file=sys.stderr)
            return 1
        print(json.dumps({"ok": True, "overview": str(args.stitch_run / "overview.png"), "meta": meta}, default=str))
        return 0

    if args.list_models:
        try:
            models = list_vision_models()
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": str(exc)}, default=str), file=sys.stderr)
            return 1
        print(
            json.dumps(
                {
                    "ok": True,
                    "default_model": _DEFAULT_MODEL,
                    "n": len(models),
                    "models": models,
                },
                indent=2,
                default=str,
            )
        )
        return 0

    mosaic_mode = args.from_map is not None
    probe_mode = (
        not mosaic_mode
        and (
            args.image is not None
            or args.etd is not None
            or args.bse is not None
        )
    )
    if not mosaic_mode and not probe_mode:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "need --from-map, --image, --list-models, or --etd/--bse",
                }
            ),
            file=sys.stderr,
        )
        return 1

    if not args.dry_run:
        key = resolve_anthropic_api_key()
        if not key:
            print(
                json.dumps(
                    {
                        "ok": False,
                        "error": (
                            "ANTHROPIC_API_KEY missing; set in local .env "
                            "or Claude API Key in .local/keys.md, or pass --dry-run"
                        ),
                    }
                ),
                file=sys.stderr,
            )
            return 1

    try:
        if probe_mode:
            # Prefer explicit --etd/--bse; --image is single-view fallback.
            summary = run_vision_image_probe(
                None if (args.etd or args.bse) else args.image,
                etd_path=args.etd,
                bse_path=args.bse,
                challenge_id=args.challenge,
                max_edge=args.max_edge,
                model=args.model,
                out_dir=args.out_dir,
                dry_run=bool(args.dry_run),
                prepared=bool(args.prepared),
            )
        else:
            src = Path(args.from_map)
            run_dir = src if src.is_dir() else src.parent
            if not (run_dir / "map.json").is_file():
                print(
                    json.dumps(
                        {"ok": False, "error": f"missing {run_dir / 'map.json'}"}
                    ),
                    file=sys.stderr,
                )
                return 1
            summary = run_vision_detect(
                run_dir,
                challenge_id=args.challenge,
                phase=args.phase,
                max_tiles=args.max_tiles,
                max_edge=args.max_edge,
                model=args.model,
                out_subdir=args.out_subdir,
                update_map=not args.no_update_map,
                dry_run=bool(args.dry_run),
            )
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}, default=str), file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
