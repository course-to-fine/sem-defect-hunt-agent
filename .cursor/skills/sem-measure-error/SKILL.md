---
name: sem-measure-error
description: >-
  Measures a feature only at about half the frame width and always with an
  error estimate. Use for try-hunt-patch-unetched length, several scan
  rotations against row noise, measure-prompt-v2, edge fits, or deciding
  whether a vision length may be submitted. Twin submit is the value only.
  A model error is not a twin tolerance.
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

Row bands on this specimen are full-width and only partly stable across repeats (correlation about 0.45–0.50). A 3-frame median does not remove them. Destripe can shrink the band without moving a step, and the operator preferred the raw `fine_zoom.png` look. One plane of three raw repeats is the vision path (`srot_angles` empty).

## Several planes

Scan bands stay on image rows. The edges move when the scan rotates. The unetched series measures the same side at `SROT_MEASURE_RAD` = 0, +0.35, −0.35 rad (`measure_at_scan_rotations`). Three raw frames at each angle. No median, no destripe, no stage map. Length is `span_px * pixel_m` along the edge normal (`fit_span_along`). The scan-rotation sign is not in the guide: try both signs and keep the unclipped span closest to the zero-rotation span. Combine with inverse variance. Repeats of one edge are not independent pixels, so `error_m` does not shrink below one pixel, and the scatter of the spans widens it when the planes disagree. `srot` is restored to 0. Tilt is not a plane: it foreshortens, and there is no tilt correction to invent.

An omitted `--srot-angles` on the series is this protocol. `--srot-angles off` keeps the one-plane vision length. `staged_hunt` still defaults to empty, so a caller that does not pass angles stays on vision.

## Accepted length

Campaign outcomes: [sem-try-hunt-campaign](../sem-try-hunt-campaign/SKILL.md).

A length enters the estimate only as “gate pass, with the cluster.” A gate fail stays out. A gate pass far from the running median of accepted values stays out: the gate compares edge uncertainty with the span it just measured, so a sharp measurement of the wrong object can pass. `combine_span_repeats` already widens `error_m` when the scan-rotation spans disagree. A check against a remembered length is not added. A consistent wrong edge still passes one trial’s gate. The cross-trial outcome class is what catches it.

Quote the median of the accepted lengths. Quote their sample standard deviation as the error on the next trial. Quote the standard error of the mean only for the combined value. The sample standard deviation of every returned length is the spread of mistakes.

On sandbox seed 237297 the 159 accepted lengths had median $5.995\times10^{-5}\,\mathrm{m}$, single-trial scatter $1.7\times10^{-7}\,\mathrm{m}$, and a standard error of $1.3\times10^{-8}\,\mathrm{m}$. That median is this seed’s repeatability. It is not the pass key and not a prior for the next specimen.

## What the error is not

`error_px` is the model's uncertainty of the span. It is not the twin tolerance. 3% of ~60 µm is 1.8 µm, so a 0.35 µm model error does not mean the value will pass.

This campaign recorded 59.92 µm ± 0.35 µm (`5.992391e-05` m, edges 130 and 643) in `traces/adversity-try-hunt-patch-unetched-20261217T000442Z/trial-000-seed237297/proposed_length.json`. That matches the practice submit `5.9875379427462836e-05` m in `traces/phase3-try-hunt-patch-unetched-r2/`, which the twin marked wrong (`value out of tolerance`, score 0). Do not submit that value again. A sandbox propose is not a grade. The passing sandbox length was `6.000011021498214e-05` m at mag 1774 (`…20261216T200152Z`).
