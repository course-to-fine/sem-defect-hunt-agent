---
name: sem-vision-prompt
description: >-
  Authors and extends versioned SEM locate vision prompts with a locked twin
  coordinate contract (u/v top-left, pixel→stage). Use when changing Claude
  defect-locate prompts, adding a task cue (gap-particle, crack, …), or
  debugging inconsistent vision JSON. Ops/prep stays in anthropic-vision-defect.
---

# SEM vision locate prompts

Code: [`src/sem_hunt/vision_prompts.py`](../../../src/sem_hunt/vision_prompts.py).  
Geometry SoT: [`docs/research/instrument-usage-guide.md`](../../../docs/research/instrument-usage-guide.md) §2.  
Prep / API ops: [anthropic-vision-defect](../anthropic-vision-defect/SKILL.md).

Never invent tilt-corrected pixel→stage maps. Recovery must set `tilt=rot=srot=0` before converting pixels to stage.

## When to use

- Adding or editing a **task cue** (e.g. gap-particle in electrode fingers).
- Changing the **JSON detection schema** or coordinate wording.
- Ensuring the mosaic probe, staged hunt, and `VisionHuntPolicy` share the same contract.

Do **not** use this skill for median stacking, dual ETD/BSE CLI recipes, or model listing — that is anthropic-vision-defect.

## Locked contract (`locate-prompt-v2`)

Bump `LOCATE_PROMPT_VERSION` when changing axes, twin map, JSON fields, or classification enums.

Every locate prompt must include:

1. **Image axes** — top-left origin; `u` = column (right); `v` = row (down).
2. **Centre** — `u_c = width/2`, `v_c = height/2`.
3. **Twin map** — image left/top ↔ higher stage $X$/$Y$:  
   $x = x_0 - (u-u_c)\cdot\mathrm{pixel}$, $y = y_0 - (v-v_c)\cdot\mathrm{pixel}$.
4. **JSON only** — `detections[]` with `u`, `v`, `radius_px`, `object_class`, `morphology`, `on_geometry`, `keep`, `label`, `confidence`, `note`.
5. **Classification** — `object_class` ∈ {particle, gap_particle, geometry, elongated, other}; `morphology` ∈ {compact, elongated, unknown}; `keep` true only for the task-cue target.
6. **Version stamp** — `LOCATE_PROMPT_VERSION` in system text and trace meta.

Constants: `COORDINATE_CONTRACT`, `CLASSIFICATION_CONTRACT`, `JSON_DETECTION_SCHEMA`, `LOCATE_PROMPT_VERSION` in `vision_prompts.py`. Unit tests assert these substrings — bump the version string when the contract changes.

`keep` is only the task class. A pillar disc, a partial film region that runs off the frame, and a square cut by the border are not centres to slew to.

Identity filtering uses structured fields first (`filter_identity_hits`); free-text regex is legacy fallback only. Deep mid/refine may also call a Haiku text judge on top-N survivors (see `vision_judge.py`).

## How to add a task cue

1. Add a short cue string to `_CUE_BY_VARIANT` in `vision_prompts.py` (keys: cue id and/or `try-hunt-*`).
2. Keep cues task-specific; do **not** put geometry rules in the cue (they live in `COORDINATE_CONTRACT`).
3. Prefer `LocatePromptSpec(task_id=…, cue_variant=…)` over free-form system text.
4. Run `uv run pytest tests/test_vision_prompts.py tests/test_vision_detect.py tests/test_vision_hunt.py`.

## Builder API

```python
from sem_hunt.vision_prompts import LocatePromptSpec, build_locate_prompts

bundle = build_locate_prompts(
    LocatePromptSpec(
        task_id="try-hunt-gap-particle",
        width_px=1024,
        height_px=768,
        detectors=("etd",),
        mag=800,
        pixel_m=1e-7,
        stage_x_m=0.0,
        stage_y_m=0.0,
        briefing="…optional challenge markdown…",
    )
)
# bundle.system, bundle.user, bundle.version, bundle.as_dict()
```

Mosaic / probe callers may keep using `vision_detect.build_vision_prompts` (wrapper).

## Callers

Both hunt engines use `LocatePromptSpec` and stamp `prompt_version` on the trace. Geometry is `hit_to_stage` only after `tilt=rot=srot=0`.

| Caller | Frames sent | Backend |
| --- | --- | --- |
| Staged hunt (`--engine staged-vision`, default) | Median stack per grid site | `live_claude_vision` or `mock_planted_vision` |
| `VisionHuntPolicy` (`--engine vision`) | The current acquire (no stack) | Same `VisionFn` |
| `vision_detect` CLI | Prepared file or tile | `call_anthropic_vision` |

Dry-run does not call the Messages API. `mock_planted_vision` projects the FakeSEM plant with the twin inverse of the map above.

## Measure length (`measure-prompt-v2`)

Separate from locate. Bump `MEASURE_PROMPT_VERSION` when axes, the JSON fields, or the repeat/noise line change. Half-width framing, `error_m`, and the three-repeat send: [sem-measure-error](../sem-measure-error/SKILL.md).

JSON is `edge_u0`, `edge_u1`, `error_px` (at least 1), `note`. Edges are column pixels. The prompt does not ask for metres. With `n_frames=3`, a horizontal band that is not in the same rows on every frame is scan noise, and the reported edges are the ones that agree.

## Live practice note

Staged hunt + deep profile may refuse submit on a local sharpness gate even when vision returns a hit — that is ops/`staged_hunt`, not a prompt-contract failure. `VisionHuntPolicy` has no sharpness gate. Practice resume/restart and ledger rules: [sem-practice-burn](../sem-practice-burn/SKILL.md).

## Agent checklist

- [ ] Cue does not contradict coordinate contract
- [ ] Image width/height passed so size + centre appear in the user prompt
- [ ] Trace stamps `prompt_version`
- [ ] No `auto*` / no tilted geometry invention
- [ ] Secrets never appear in prompts or logs
