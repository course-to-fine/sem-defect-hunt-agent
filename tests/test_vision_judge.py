"""Text-only identity judge (no live Anthropic calls)."""

from __future__ import annotations

from sem_hunt.vision_judge import (
    apply_judge_filter,
    build_judge_prompts,
    judge_hits,
    parse_judge_decisions,
)


def test_parse_judge_decisions_plain_and_fenced():
    plain = (
        '{"decisions":[{"index":0,"keep":true,"reason_code":"ok"},'
        '{"index":1,"keep":false,"reason_code":"geometry_fp"}]}'
    )
    decs = parse_judge_decisions(plain)
    assert len(decs) == 2
    assert decs[0]["keep"] is True and decs[0]["reason_code"] == "ok"
    assert decs[1]["keep"] is False and decs[1]["reason_code"] == "geometry_fp"

    fenced = "```json\n" + plain + "\n```\n"
    assert len(parse_judge_decisions(fenced)) == 2


def test_parse_judge_decisions_empty():
    assert parse_judge_decisions("") == []
    assert parse_judge_decisions("not json") == []


def test_build_judge_prompts_includes_cue_and_candidates():
    system, user = build_judge_prompts(
        task_id="try-hunt-particle-find",
        hits=[
            {
                "label": "bead",
                "note": "compact",
                "object_class": "particle",
                "morphology": "compact",
                "keep": True,
                "confidence": 0.8,
                "radius_px": 12.0,
            }
        ],
    )
    assert "JSON only" in system or "json" in system.lower()
    assert "try-hunt-particle-find" in user
    assert "loose particle" in user.lower() or "particle" in user.lower()
    assert "decisions" in user
    assert "bead" in user


def test_judge_hits_with_injected_call_fn():
    hits = [
        {
            "label": "bead",
            "note": "compact",
            "object_class": "particle",
            "keep": True,
            "confidence": 0.9,
            "radius_px": 15.0,
        },
        {
            "label": "corner",
            "note": "pad corner",
            "object_class": "geometry",
            "keep": False,
            "confidence": 0.8,
            "radius_px": 40.0,
        },
    ]

    def fake_call(*, system, user, model, api_key, max_tokens):
        del system, user, model, api_key, max_tokens
        raw = (
            '{"decisions":[{"index":0,"keep":true,"reason_code":"ok"},'
            '{"index":1,"keep":false,"reason_code":"geometry_fp"}]}'
        )
        return raw, {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15}

    judged, meta = judge_hits(
        hits,
        task_id="try-hunt-particle-find",
        call_fn=fake_call,
    )
    assert meta["skipped"] is False
    assert judged[0]["judge_keep"] is True
    assert judged[0]["judge_reason"] == "ok"
    assert judged[1]["judge_keep"] is False
    assert judged[1]["judge_reason"] == "geometry_fp"
    kept = apply_judge_filter(judged)
    assert len(kept) == 1
    assert kept[0]["label"] == "bead"


def test_judge_hits_empty():
    judged, meta = judge_hits([], task_id="generic")
    assert judged == []
    assert meta["skipped"] is True
