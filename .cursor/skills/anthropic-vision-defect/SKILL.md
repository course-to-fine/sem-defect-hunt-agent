---
name: anthropic-vision-defect
description: >-
  Runs Anthropic multimodal defect ID on prepared SEM frames (median stack;
  ETD+BSE when both exist). Use when probing vision token cost, scoring mosaic
  tiles, listing vision-capable models, or wiring Claude image calls for
  3.2 Defect Hunt. Never starts a challenge; never logs API keys.
---

# Anthropic vision defect ID

Code: [`src/sem_hunt/vision_detect.py`](../../../src/sem_hunt/vision_detect.py). Denoise: [`imaging.py`](../../../src/sem_hunt/imaging.py) + [DC-001](../../../docs/research/decision-cards/DC-001-frame-denoise.md). Detectors: [sem-operator-controls.md](../../../docs/research/sem-operator-controls.md).

**Prompt authoring** (coordinate contract, task cues, version bumps): [sem-vision-prompt](../sem-vision-prompt/SKILL.md) → [`vision_prompts.py`](../../../src/sem_hunt/vision_prompts.py). This skill owns prep/ops only.

Never start a challenge. Never print or commit API keys.

## Auth

Resolve key in order: `ANTHROPIC_API_KEY` env → local `.env` → `Claude API Key` line in gitignored `.local/keys.md`.

```bash
uv sync --group vision
```

## Always prepare images first

Do **not** send a raw single acquire when a stack is available, except the unetched measure below.

1. Acquire a short stack (`n` ≈ 4–8) at fixed pose.
2. Reduce with **median** (`imaging.combine_stack` / `acquire_stack`) unless measuring SI size (then stack-only; no spatial/DL denoise).
3. Only then call vision. Pass `--prepared` on the CLI so `probe.json` records that prep.

Staged hunt follows this stack rule for locate. `VisionHuntPolicy` (`--engine vision`) does not: the explore loop has one frame per step and sends that frame. Do not add a stack inside the policy unless the hunt loop acquires one.

**Unetched measure.** Search and context still use a 3-frame median plus `destripe_rows`. The length does not. Send three raw repeats of the measure pose together (`measure-prompt-v2`). Do not median-stack them and do not row-destripe them. Rules: [sem-instrument-operate](../sem-instrument-operate/SKILL.md), [sem-measure-error](../sem-measure-error/SKILL.md).

**Caveat (2026-12-15).** The first token probe used `traces/sandbox-particle-find-frame.png` **without** median stacking. Treat that run as plumbing only; re-probe on stacked frames for real defect-ID / token baselines.

Preferred prepared artifact when available: `traces/sandbox-mems-stack8-median.png` (vs `-single.png`).

## Dual detector (ETD + BSE)

When both channels exist for the same field, send **both** in one Messages call:

| Channel | Contrast | Twin knob |
| --- | --- | --- |
| ETD | Topography (particles, cracks, relief) | `detector=etd` |
| BSE | Materials / Z | `detector=bse` |

```bash
uv run python -m sem_hunt.vision_detect \
  --etd traces/survey-mems-mosaic-etd_15kv/overview.png \
  --bse traces/survey-mems-mosaic-bse_15kv/overview.png \
  --challenge try-hunt-particle-find \
  --prepared
```

Coordinates are reported on the **first** image grid (ETD when both flags are set). Mosaic tile scoring (`--from-map`) remains single-tile; prefer dual probe for field-level review.

## Model choice (image tasks)

List live image-capable models (ranked for this campaign):

```bash
uv run python -m sem_hunt.vision_detect --list-models
```

| Role | Model id | When |
| --- | --- | --- |
| **Default defect-ID** | `claude-sonnet-5-5` | Prepared single or dual-detector probe; mosaic tiles |
| Cheap tile sweep | `claude-haiku-5-5` | Many tiles / budget metering |
| Hard / ambiguous | `claude-opus-5-5` or `claude-fable-5-2` | Conflicting ETD vs BSE, weak SNR |

All current active Claude API models report `capabilities.image_input.supported`. Prefer Sonnet 5.5 for vision JSON defect contracts (speed vs quality). Re-run `--list-models` after Anthropic retirements; do not hard-code retired dated ids.

## Hunt wiring

Locate hunts call `live_claude_vision` (`staged_hunt.py`), which uses `call_anthropic_vision` and the locate-prompt contract. They do not start a challenge. Prompt wording stays in [sem-vision-prompt](../sem-vision-prompt/SKILL.md). Deep mid/refine may also call a text-only Haiku judge (`vision_judge.py`) on top-N candidates after structured identity filtering — no image in that call.

| Engine | Prep | Command |
| --- | --- | --- |
| `staged-vision` (default) | Median stack, then Claude | `sem_hunt.practice` / `sandbox_adversity` |
| `vision` (`VisionHuntPolicy`) | Current acquire; no stack | `--engine vision` |

Dry-run passes `mock_planted_vision` and does not spend API tokens (judge skipped for mock). Live default model is `claude-sonnet-5-5` (`--model`).

## CLI recipes

Single prepared frame + token usage:

```bash
uv run python -m sem_hunt.vision_detect \
  --image traces/sandbox-mems-stack8-median.png \
  --challenge try-hunt-particle-find \
  --prepared
```

Mosaic tiles (after survey run):

```bash
uv run python -m sem_hunt.vision_detect \
  --from-map traces/survey-mems-mosaic-etd_15kv \
  --challenge try-hunt-particle-find \
  --phase hires --max-tiles 4
```

Dry plumbing (no API):

```bash
uv run python -m sem_hunt.vision_detect --image PATH --dry-run
```

Artifacts under `traces/vision-probe-*/` or `<run>/vision/`: `probe.json` / `candidates.json`, `raw_response*.json*`, highlights. Usage fields: `input_tokens`, `output_tokens`, `total_tokens`.

## Agent checklist

1. Confirm auth without echoing the key.
2. Prepare frames (median stack); prefer ETD+BSE pair.
3. `--list-models` if default id may be stale; else use `claude-sonnet-5-5`.
4. Run probe; record usage + `prepared` in lab notes.
5. Do not open scored `hunt-*` or invent twin OpenAPI from the vision path.
