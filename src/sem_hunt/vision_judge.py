"""Text-only Claude judge for mid/refine locate candidates (no image)."""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping, Sequence

from sem_hunt.vision_prompts import cue_for_task

DEFAULT_JUDGE_MODEL = "claude-haiku-5-5"

_REASON_CODES = frozenset(
    {"ok", "geometry_fp", "elongated", "finger_tip", "wrong_class", "other"}
)

JudgeCallFn = Callable[..., tuple[str, dict[str, int]]]
"""(system, user, model, api_key, max_tokens) → (text, usage)."""


def _extract_json_object(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    if not raw:
        return {}
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw, re.IGNORECASE)
    if fence:
        raw = fence.group(1).strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        return {}
    raw = raw[start : end + 1]
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def parse_judge_decisions(text: str) -> list[dict[str, Any]]:
    """Parse judge JSON into a list of decision dicts with index/keep/reason_code."""
    data = _extract_json_object(text)
    items = data.get("decisions") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    out: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        try:
            idx = int(it["index"])
        except (KeyError, TypeError, ValueError):
            continue
        keep_raw = it.get("keep")
        if isinstance(keep_raw, bool):
            keep = keep_raw
        elif str(keep_raw).strip().lower() in {"true", "1", "yes"}:
            keep = True
        elif str(keep_raw).strip().lower() in {"false", "0", "no"}:
            keep = False
        else:
            continue
        reason = str(it.get("reason_code") or "other").strip().lower()
        if reason not in _REASON_CODES:
            reason = "other"
        out.append({"index": idx, "keep": keep, "reason_code": reason})
    return out


def build_judge_prompts(
    *,
    task_id: str,
    hits: Sequence[Mapping[str, Any]],
    cue: str | None = None,
) -> tuple[str, str]:
    """Build system/user prompts for the text-only identity judge."""
    cue_text = (cue if cue is not None else cue_for_task(task_id)).strip()
    system = (
        "You are an SEM defect-hunt identity judge. "
        "Given task cue and candidate detections (no image), decide keep/reject "
        "for each candidate. Respond with JSON only — no markdown fences, no prose."
    )
    candidates: list[dict[str, Any]] = []
    for i, h in enumerate(hits):
        candidates.append(
            {
                "index": i,
                "label": h.get("label"),
                "note": h.get("note"),
                "object_class": h.get("object_class"),
                "morphology": h.get("morphology"),
                "on_geometry": h.get("on_geometry"),
                "keep": h.get("keep"),
                "confidence": h.get("confidence"),
                "radius_px": h.get("radius_px"),
            }
        )
    user = (
        f"Task id: {task_id}\n"
        f"Task cue:\n{cue_text}\n\n"
        f"Candidates:\n{json.dumps(candidates, indent=2)}\n\n"
        "Return JSON only:\n"
        '{"decisions":[{"index":<int>,"keep":<bool>,'
        '"reason_code":<"ok"|"geometry_fp"|"elongated"|"finger_tip"|"wrong_class"|"other">}]}\n'
        "Include one decision per candidate index. "
        "Set keep=false for die geometry, bare finger tips, elongated comb/fiber, "
        "or wrong object class for this cue."
    )
    return system, user


def _default_text_call(
    *,
    system: str,
    user: str,
    model: str,
    api_key: str | None,
    max_tokens: int,
) -> tuple[str, dict[str, int]]:
    from sem_hunt.vision_detect import resolve_anthropic_api_key

    key = resolve_anthropic_api_key(api_key)
    if not key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY missing (set in local .env or .local/keys.md; never commit)"
        )
    try:
        import anthropic
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "anthropic package not installed; run: uv sync --group vision"
        ) from exc

    client = anthropic.Anthropic(api_key=key)
    msg = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    parts: list[str] = []
    for block in msg.content:
        text = getattr(block, "text", None)
        if text:
            parts.append(str(text))
    usage = {
        "input_tokens": int(getattr(msg.usage, "input_tokens", 0) or 0),
        "output_tokens": int(getattr(msg.usage, "output_tokens", 0) or 0),
    }
    usage["total_tokens"] = usage["input_tokens"] + usage["output_tokens"]
    return "\n".join(parts), usage


def judge_hits(
    hits: Sequence[Mapping[str, Any]],
    *,
    task_id: str,
    cue: str | None = None,
    model: str = DEFAULT_JUDGE_MODEL,
    api_key: str | None = None,
    max_tokens: int = 512,
    call_fn: JudgeCallFn | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Judge top candidates; stamp ``judge_keep`` / ``judge_reason`` on copies.

    Returns ``(judged_hits, meta)`` where meta has ``usage``, ``raw``, ``decisions``.
    Hits with ``judge_keep is False`` are still returned (caller filters).
    Empty input returns immediately with zero usage.
    """
    base = [dict(h) for h in hits]
    if not base:
        return [], {
            "usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
            "raw": "",
            "decisions": [],
            "skipped": True,
        }

    system, user = build_judge_prompts(task_id=task_id, hits=base, cue=cue)
    caller = call_fn or _default_text_call
    raw, usage = caller(
        system=system,
        user=user,
        model=model,
        api_key=api_key,
        max_tokens=max_tokens,
    )
    decisions = parse_judge_decisions(raw)
    by_index = {int(d["index"]): d for d in decisions}
    for i, hit in enumerate(base):
        dec = by_index.get(i)
        if dec is None:
            # Missing decision: leave unmarked (caller may keep).
            continue
        hit["judge_keep"] = bool(dec["keep"])
        hit["judge_reason"] = str(dec["reason_code"])
    return base, {
        "usage": usage,
        "raw": raw,
        "decisions": decisions,
        "skipped": False,
        "model": model,
    }


def apply_judge_filter(
    hits: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Drop hits explicitly rejected by the text judge (``judge_keep is False``)."""
    out: list[dict[str, Any]] = []
    for h in hits:
        d = dict(h)
        if d.get("judge_keep") is False:
            d["filtered"] = f"judge:{d.get('judge_reason') or 'other'}"
            continue
        out.append(d)
    return out
