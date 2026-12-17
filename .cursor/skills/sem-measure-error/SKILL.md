---
name: sem-measure-error
description: >-
  Measures a feature only at about half the frame width and always with an
  error estimate. Use for try-hunt-patch-unetched length, measure-prompt-v2,
  edge fits, or deciding whether a vision length may be submitted. Twin
  submit is the value only. A model error is not a twin tolerance.
---

# Measurement with error

Code: [`estimators.py`](../../../src/sem_hunt/estimators.py) (`SQUARE_FRAME_FRAC`, `fit_edges`), [`vision_prompts.py`](../../../src/sem_hunt/vision_prompts.py) (`measure-prompt-v2`). Prompt contract for locate stays in [sem-vision-prompt](../sem-vision-prompt/SKILL.md). Prep split: [sem-instrument-operate](../sem-instrument-operate/SKILL.md).

Unetched is MEASURE length, axis `u` (vertical edges, horizontal span), metres, 3% relative, metalens `ANOMALOUS_SQUARE`.

## When a length is allowed

Take the fine length only when the feature is about half the frame **width**.

- `SQUARE_FRAME_FRAC = 0.5`, `SQUARE_FRAME_BAND = 0.08`, so span/width in [0.40, 0.60].
- `mag_for_square_frame` returns `None` inside that band. That stops the zoom.
- A clipped fit is not a size. See the instrument skill before doubling magnification.
- A coarse, mid, or fine framing fit is how you choose magnification. It is not the recorded length.

## Error on every measurement

| Source | Error |
| --- | --- |
| `EdgeFit` | `error_m = max(sigma_px, 1) * abs(pixel_m)` |
| Locate hit | one pixel |
| Vision length | `error_px` from the model, floor 1 after scale, times the live pixel |

The estimate payload and the operator fit line carry `error_m`. The twin submit body is `value` only. The gate fails when `error_m` is missing. Pixel size is the live readout; fallback `hfw = 0.127/mag`, `pixel = hfw/width`. Live frames are 1024×768.

## Vision length (`measure-prompt-v2`)

Bump `MEASURE_PROMPT_VERSION` when axes, JSON fields, or the repeat/noise instruction change.

- One frame: "You measure one SEM frame."
- Three frames: repeats of the same field, in order. A horizontal band that is not in the same rows on every frame is scan noise. Report the vertical edges that agree.
- JSON only: `edge_u0`, `edge_u1`, `error_px` (≥ 1), `note`. Edges are column pixels, top-left origin. The prompt does not ask for metres. Scale by the first frame's `scale_u`, then multiply by the live pixel.
- Send the three repeats as labeled images. Do not average them first. `prepare_gray_for_vision` still percentile-stretches each gray to RGB.

Row bands on this specimen are full-width and only partly stable across repeats (correlation about 0.45–0.50). A 3-frame median does not remove them. Destripe can shrink the band without moving a step, and the operator preferred the raw `fine_zoom.png` look. The measure path stays three raw repeats.

## What the error is not

`error_px` is the model's uncertainty of the span. It is not the twin tolerance. 3% of ~60 µm is 1.8 µm, so a 0.35 µm model error does not mean the value will pass.

This campaign recorded 59.92 µm ± 0.35 µm (`5.992391e-05` m, edges 130 and 643) in `traces/adversity-try-hunt-patch-unetched-20261217T000442Z/trial-000-seed237297/proposed_length.json`. That matches the practice submit `5.9875379427462836e-05` m in `traces/phase3-try-hunt-patch-unetched-r2/`, which the twin marked wrong (`value out of tolerance`, score 0). Do not submit that value again. A sandbox propose is not a grade. The passing sandbox length was `6.000011021498214e-05` m at mag 1774 (`…20261216T200152Z`).
