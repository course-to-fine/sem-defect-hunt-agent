---
name: sem-instrument-operate
description: >-
  Sets SEM focus, brightness, contrast, magnification, and dwell before any
  software denoise, for try-hunt-patch-unetched and other measure frames.
  Use when parking focus or contrast, framing a square, judging a washed or
  charged frame, or deciding whether to walk the stage. Display mapping is
  not SNR.
---

# Instrument operation

Controls digest: [sem-operator-controls.md](../../../docs/research/sem-operator-controls.md). Display vs SNR: [DC-002](../../../docs/research/decision-cards/DC-002-instrument-snr-controls.md). Gates: [sem-operator-loop](../sem-operator-loop/SKILL.md). Length: [sem-measure-error](../sem-measure-error/SKILL.md).

Read the live schema for min/max. Do not invent ranges. Known on this twin: mag wheel 100–500000 (a request of 50 is clamped to 100; widest frame hfw ≈ 0.127/mag = 1.27 mm), dwell 1e-7–1e-5 s, contrast 0–100%, brightness −50–50%, focus 0.0015–0.04 m. Brightness and contrast are display mapping, not metrology SNR.

## Order

1. Get the feature in frame by zooming out or in.
2. Focus with local computer vision. Only a focused frame goes to the vision model.
3. Set brightness and contrast on a fresh acquire after the focus sweep.
4. Software (median, destripe, percentile stretch) only after that instrument frame is the one you would measure.

Unetched (`square_zoom`) does not walk the stage while the target can be acquired by zoom. Walk the grid only after zoom-out and zoom-in both miss. Other tasks still walk the grid.

## Focus, brightness, contrast

On a framed square, `park_fine_focus` tries 0, ±50, ±100, ±150 µm and leaves the start unless a neighbour is at least 8% sharper. Do not run the coarse ±800 µm walk on that pose.

`park_measure_cb` can park the first pair whose `_contrast_quality` is positive, then the focus sweep charges the sample. A later acquire can sit near the white rail even though the early score passed. Re-score brightness and contrast after focus, on a new frame. If the floor has climbed, lower brightness. A positive early score is not proof the measure frame is good.

`_contrast_quality` is negative when p10 > 28000, when the fraction of pixels on the rails (≤32 or ≥65000) exceeds 0.02, or when the row-highpass p99 exceeds the step (p90−p10). A washed frame is not a measurement and not a stage slew. Do not raise unetched measure dwell to 5 µs, and do not scale contrast by dwell. That mapping crushed the step.

## Search prep vs measure prep

Search and context still use a short 3-frame median, then `destripe_rows`. The measure pose does not. Acquire three frames (`pipeline=repeat`, `fine_zoom_00.png` … `02.png`) and send them together. Do not median-stack them. Do not row-destripe them.

## Magnification

After context `keep=true`, aim the half-width magnification from the reported `radius_px`. `_context_accept` currently returns only that a verdict exists and then steps magnification, so the radius is discarded. The next edit uses the radius.

A clipped fit is not a size, and the zoom doubles. `_object_touches_border` flags the whole horizontal profile, so a metalens disc on the border marked an in-frame square clipped (edges inside, span ~100 px at mag 200) and the ladder doubled instead of aiming ~mag 1000. Clip means the measured feature's edges touch the border. A neighbour on the border does not.

Image left/top is higher stage X/Y. Leave that sign as the twin defines it.

## This campaign

Seed 237297, trace `traces/adversity-try-hunt-patch-unetched-20261217T000442Z`. Wide-field working display was contrast 59, brightness 10, ETD, dwell 0.5 µs, 15 kV. That pair is not a required recipe: the passing sandbox (`…20261216T200152Z`, 60.0 µm) acquired at contrast 5.9. After the focus sweep the measure repeats charged to p50 ~50k (the earlier `fine_zoom.png` was ~31k). The operator kept the three raw repeats and rejected the stacked, destriped measure.
