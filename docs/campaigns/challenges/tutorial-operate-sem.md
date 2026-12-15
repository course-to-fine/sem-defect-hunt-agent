# Operate the SEM — standard imaging session

Cleaned digest of the Bracara standalone simulator **SOP · Standard SEM imaging session** (steps 0–9 + troubleshooting). Teaches how a real instrument is run; the sim starts **ready to image**, so steps 1–3 are optional in-UI.

**Contest mapping:** [sem-operator-controls.md](../../research/sem-operator-controls.md). **HTTP:** [twin-api.md](../../research/twin-api.md). **Competition flow:** [tutorial-competition-server.md](tutorial-competition-server.md) (step 7: do this on the standalone page — not while a scored/practice run is attached).

## Framing

- Simulator starts with sample loaded, high vacuum, beam on.
- Steps **1–3** teach exchange / pump / beam-on; skip them when already ready.
- Real-SEM safety the tutorial emphasises: never vent with HV on; never open the chamber under vacuum; wear gloves when handling stubs.

## 0 · Scope and safety

Procedure runs from sample exchange to a focused, stigmated capture. Interactive walkthrough (▶) highlights each control live.

## 1 · Sample exchange

Vacuum panel: Pump/Vent, High/Low Vacuum, chamber pressure, sample exchange and coating.

1. **Column → Beam On** to switch the beam **off** (HV must be off before venting).
2. **Vacuum → Vent.** Chamber lamp blinks amber while venting, then red (vented, 760 Torr).
3. **Unload sample**, pick specimen under **Navigation → Sample holder**, **Load sample**. Stage returns home. Vented + empty: Load enabled; Beam on interlocked.
4. **Insulators only** (polymer prints, oxides, biology): while vented, pick **Sputter coating** (Au, Pt, or C). Uncoated insulators charge, glow, and drift. Example: TPP with 10 nm Au.

**Pedagogy:** real labs coat in a separate benchtop coater; the sim folds coating into the vented chamber for teaching charge mitigation.

## 2 · Pump down

1. **Pump.** Roughing takes the first decades quickly; turbo reaches ~$3\times10^{-6}$ Torr.
2. Wait for the green **high vacuum** lamp. Beam cannot turn on before this (HV interlocked while pressure falls).

## 3 · Beam on

1. **Column → High Voltage:** ~15 kV for conductive samples; 1–5 kV for insulators or surface-sensitive work.
2. **Detectors:** ETD for topography; LVD in Low Vacuum.
3. **Beam On.** HV ramps ~2.5 s; image appears. Then use Auto focus, Stigmator, Beam Shift, spot preview, wobble as needed.

## 4 · Find the sample

1. Click the monitor (blue frame) to take control.
2. Wheel down to low magnification (100–400×).
3. Rough focus: hold W/S, or **Auto focus**, until edges are sharp.

## 5 · Navigate the stage

1. Drag the image, or type X/Y under **Navigation → Stage**. Fine moves at high mag: **Beam Shift** 2D box. Centre the feature.
2. Set working distance (Z). ~10 mm default; shorter for resolution, longer for depth of field. Touch alarm stops the stage before the pole piece.
3. Tilt (T) for side walls. **Home** resets all axes.

## 6 · Magnify and refocus

1. Zoom in steps (e.g. 1 k → 5 k → 20 k×), refocusing each time. Focus sensitivity rises with mag; W/S step scales with it.
2. Enable **Reduced** area (X) for a faster refresh box while focusing.

## 7 · Correct astigmatism

0. **Column alignment first:** after beam on, Gun tilt X/Y (then shift) for max brightness. At ~5 k× with **Wobble**, adjust Aperture X/Y until the image stops swinging sideways and only pulses in/out of focus.
1. At ≥5–10 k×, under/over focus. Streaked blur that flips direction → astigmatism.
2. **Alignments → Final Lens Alignment:** Lens Modulator (= Wobble, V); drag Lens Align until pulse-only. Optional Stigmator Alignment.
3. **Beam → Stigmator** (or A/D, Q/E, Shift+right-drag): sharpest image, refocus, repeat until pulse-only. Spot preview small and round.

## 8 · Optimise and capture

1. Turn Wobble and Reduced off; touch up focus.
2. **Detectors → ABC**, then fine-tune contrast (edges not saturated) and brightness (mid-tones).
3. Spot and dwell: larger spot or longer dwell → less noise.
4. **Slow scan capture** (Space), wait for the pass, **Save PNG**.

## 9 · End of session

Beam off → Vent → Unload sample → **Pump** the empty chamber so the instrument is left under vacuum.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Black screen | Beam off, still ramping, or no sample (check Instrument lamps) |
| Cannot find focus | Drop to low mag, Auto focus, zoom back |
| Never quite sharp | Astigmatism (step 7) |
| Drift / oxide or polymer glows white | Charging: coat (1.4); lower kV (~1–2 kV); smaller spot / shorter dwell; or BSED |
| Horizontal sharp/blurred bands | Focus changing during slow scan — enable TV scan near Wobble |
| Stage stops moving up | Touch alarm — increase WD |

## Contest note

Challenge runs lock `specimen`, `seed`, `load`, `unload`, `clearHistory` (and usually autos); pillar taper also locks `coat`. Skillful Defect Hunt work maps mainly to steps **4–8** (navigate, focus, stig, SNR) via twin `set` / `act` — see [sem-operator-controls.md](../../research/sem-operator-controls.md).

## Source

| Item | Value |
| --- | --- |
| Scrape date | 2026-12-14 |
| Primary raw (gitignored) | `.local/raw_viewer_remote.md` (SOP · Standard SEM imaging session) |
| Corroboration | `.local/raw_tutorial_connected.md` — Operate-the-SEM steps 1–2 only, truncated mid–2.2, repeated 15× |
| Related | [tutorial-competition-server.md](tutorial-competition-server.md), [sem-operator-controls.md](../../research/sem-operator-controls.md) |
