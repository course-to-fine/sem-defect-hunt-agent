# Phase 2 sandbox validation — particle-find identity gates

Date: 2026-12-15. Sandbox only (`POST /v1/sessions`). No `Client.start`, no submit, no attempt burn.

Prior practice burns: [phase2-particle-find-review.md](phase2-particle-find-review.md). Adversity ops: [sandbox-adversity.md](sandbox-adversity.md). Skills: [sem-campaign-report](../../.cursor/skills/sem-campaign-report/SKILL.md), [anthropic-vision-defect](../../.cursor/skills/anthropic-vision-defect/SKILL.md), [sem-vision-prompt](../../.cursor/skills/sem-vision-prompt/SKILL.md).

**Engine under test:** `--engine staged-vision --profile deep` (median stack + mid/refine + sharp/identity gates). Not `--engine vision` (`VisionHuntPolicy`).

## Verdict

**CONDITIONAL GO** for a live practice resume.

| Criterion | Result |
| --- | --- |
| Pipeline completes (recover → focus → mid → refine → propose-only) | **pass** |
| Empty / non-particle mid+refine → `gate_ok` false, `answer` null | **pass** (fixes A3 coarse-fallback submit) |
| Particle-like refine → `gate_ok` true + operator PNG OK | **not demonstrated** (this seed: featureless mid/refine FOVs) |
| Dual-detector mid path runs | **pass** (ETD+BSE; both zero hits) |
| No challenge start / submit | **pass** |

Refuse path is good enough to avoid burning an attempt on empty refine. Locate quality is still weak: coarse labeled a hit in nearly every cell, then mid/refine landed on blank noise and correctly refused. Do **not** submit on the next live run unless mid and refine PNGs show a compact contaminant under operator eye.

## Command

```bash
uv sync --group live --group vision
# Closed orphan sandbox first (429 sandboxes_per_operator); left practice session alone
uv run python -m sem_hunt.sandbox_adversity \
  --task try-hunt-particle-find --specimen mems \
  --engine staged-vision --profile deep --trials 1 \
  --master-seed 11 --model claude-sonnet-5-5 \
  --out-root traces
```

## Artifacts

| | Path |
| --- | --- |
| Campaign | `traces/adversity-try-hunt-particle-find-20261216T020617Z/` |
| Trial | `…/trial-000-seed133802/` |
| Trial report | [`report.md`](../../traces/adversity-try-hunt-particle-find-20261216T020617Z/trial-000-seed133802/report.md) |
| Coarse rep | `…/staged/coarse_00.png` |
| Mid ETD / BSE | `…/staged/mid_refine.png`, `mid_refine_bse.png` |
| Refine | `…/staged/refine.png` (+ parked/retry) |

## Outcome (seed 133802)

| Meter | Value |
| --- | --- |
| Actions / instrument / wall | 203 / $\approx 267\,\mathrm{s}$ / $\approx 722\,\mathrm{s}$ |
| Vision tokens | $\approx 1.91\times 10^{5}$ total |
| Coarse | $7\times 7$ grid; `n_hits=49`; `reject_geometry=true`; `weak_consensus=true` |
| Mid | `n_hits=0` (ETD and BSE); `mid_miss=true` |
| Refine | `n_hits=0` |
| Propose | `answer=null`, `gate_ok=false` |
| Gate reasons | mid no particle-like hit; `require_refine_hit` and `refine_best is None` |

Coarse cells still return confident “loose particle” notes on patterned die (geometry cue/filter does not stop over-firing). After slew, mid and refine frames are essentially blank noise — vision returns empty lists and the deep gates refuse. That is the A3 failure mode fixed: no coarse-stage fallback answer.

## What changed since A3 (code)

- Particle cue + [`vision_filter.py`](../../src/sem_hunt/vision_filter.py) geometry reject
- Deep: require mid hit, require refine hit, no coarse submit fallback
- Physical-size ranking; dual-detector mid confirm
- Offline pytest for filter / refuse-on-empty-refine

## Ops before live resume

1. Human OK on this note (CONDITIONAL GO).
2. Prefer leaner survey (`--grid-half 1` or stop early if mid empty) — full $7\times 7$ burns wall on FP coarse cells.
3. Resume only (do not `--restart` without a written reason); 2 attempts left on open practice session.
4. Cap **one** submit; abort if mid PNG is blank or geometry.

```bash
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find \
  --engine staged-vision --profile deep --grid-half 1 \
  --trace traces/phase2-live-particle-find-a4.jsonl \
  --out-dir traces/phase2-live-particle-find-a4
```

Ledger: [attempt-ledger.md](challenges/attempt-ledger.md). Burn skill: [sem-practice-burn](../../.cursor/skills/sem-practice-burn/SKILL.md).

## Explicitly out of scope

- Scored `hunt-particle-find`
- Promoting `--engine vision` as the deep burn path
- Claiming twin-graded locate or calibrated FP rate

## Does not claim

A solved practice particle-find, or that coarse “loose particle” labels are true positives on sandbox `mems`.
