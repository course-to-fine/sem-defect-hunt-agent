# Sandbox sample survey

Pre–Phase 2 exploration: open a **sandbox** session, tile the specimen, record every frame, and build a provisional map of sample borders, die repeats, and anomaly candidates. No challenge start, no submit, no attempt-ledger burn.

Status SoT for practice/score gates: [milestones.md](milestones.md). Modes: [playing-field.md](../research/playing-field.md#modes-and-budgets-glossary). Stage/image geometry: [instrument-usage-guide.md](../research/instrument-usage-guide.md).

## Goals

1. Cover the stub / die with an HFW-stepped overview mosaic.
2. Estimate **sample borders** (patterned content vs empty stub) as a stage AABB.
3. Estimate **die pitch** (lattice period) inside the borders when repeats exist.
4. Rank provisional **defect / contaminant** candidates for human review.
5. Persist every survey acquire as a 16-bit PNG plus pose metadata.
6. Capture a **mag × HV ladder** at top hotspots for browser review / later annotation.

## Hard rules

- Sandbox only: `POST /v1/sessions` / `SemTwinSession.open_sandbox`. Never `Client.start`, never `submit`.
- Do not invent die extents or pitch in research SoT until measured; write results into the run `map.json`.
- Secrets stay out of git; write artifacts under gitignored `traces/`.
- Does **not** unlock Phase 2 practice — survey is free-instrument exploration only.

## Specimen / seed

| Default | Notes |
| --- | --- |
| Specimen `asic` | Die-like layout used by track crack/short briefings |
| Seed `1` | Reproducible; change deliberately |

CLI overrides: `--specimen`, `--seed`. Confirm loadable keys via live `schema` / sandbox open (`mems`, `soimems`, `metalens` as available).

## Phase recipe

| Phase | Mag / SNR | Motion | Output |
| --- | --- | --- | --- |
| A Overview | mag ~150, 15 kV ETD, short dwell | HFW-stepped grid (~0.75× hfw) | Tile PNGs + textures |
| B Borders | same | Threshold texture → stage AABB | `borders` in `map.json` |
| C Die repeats | mag ~400 | Mid tiles inside AABB; 2D autocorrelation | `lattice` (or `pitch_uncertain`) |
| D Ladder | see below | Top hotspots + optional lattice cells | Multi-scale / multi-HV tiles + `candidates` |

### Mag × HV ladder (phase D)

| | Default |
| --- | --- |
| Mags | 150, 400, 800, 1600 (`--ladder-mags`) |
| Full HV set (DC-003) | `15000:etd`, `5000:etd`, `15000:bse` (`--ladder-hv`) |
| Full ladder | Top **N=3** scored hotspots (`--full-ladder-hotspots`) |
| Other sites | Mag ladder only at survey **15 kV ETD** |

Dedup key: stage rounded to $1\,\mu\mathrm{m}$, mag, hv, detector (overview / pitch tiles count). Caps: `--max-tiles`, `--max-instrument-s`. Always `close()` the session.

## Artifacts

```text
traces/survey-<specimen>-<seed>-<utc>/
  survey.jsonl
  map.json              # borders, lattice, tiles (+ hv/detector), overview_meta, candidates
  review.html           # click overview → mag/HV gallery; export annotations.json
  tiles/*.png
  overview.png
```

Each tile record: path, stage $x$/$y$, `mag`, `hfw`, `pixel`, `hv`, `detector`, optional `res`/`dwell`, shape, phase, optional score/labels.

`overview_meta` maps the sidebar image → stage for click-to-zoom.
After a hi-res mosaic, the overview is a **stage-space stitch** of those FOVs
(correct aspect, SEM +X/+Y toward image left/top)—not a square contact sheet of
the old low-mag extent pass. Rebuild anytime with:

```bash
uv run python -m sem_hunt.survey_review traces/survey-mems-mosaic --rebuild-overview
```

## Review

```bash
# After a survey (also written automatically at end of run):
uv run python -m sem_hunt.survey_review traces/survey-mems-hires2
# Open review.html:
# - stage-space mosaic: zoom out shows neighboring FOVs, not a lone shrunk tile
# - click overview → zooms mosaic on that stage point
# - drag to pan; scroll to zoom (focus follows view centre)
# - Mark sphere (or press s): click bead centre, drag to rim, Save sphere
#   → annotations store stage centre + radius_m (export JSON)
```

## Hi-res / denoise pass (after extent)

Uses DC-002 long dwell (~5 µs) + DC-001 median stack at blob hotspots, **or** a full-extent overlapping mosaic so every overview click has a covering hi-res tile.

### Hotspots (sparse)

```bash
uv run python -m sem_hunt.survey_hires \
  --from-map traces/survey-mems-extent-stage \
  --out traces/survey-mems-hires \
  --hires-mag 1200 --frames 4 --combine median \
  --max-hotspots 8 --grid-half 1
open traces/survey-mems-hires/review.html   # filter: hires
```

### Full-extent mosaic (click-anywhere coverage)

Tiles the mapped `borders` AABB at mag ~500 with ~0.7×HFW steps, copies overview tiles into the out map for review click→stage, and stacks 2 frames by default:

```bash
uv run python -m sem_hunt.survey_hires \
  --from-map traces/survey-mems-extent-stage \
  --out traces/survey-mems-mosaic \
  --mosaic --hires-mag 500 --frames 2 --combine median \
  --autofocus-every 4 --max-tiles 120 --max-instrument-s 1800
open traces/survey-mems-mosaic/review.html
```

## CLI

```bash
uv sync --group live   # live twin; dry-run needs only uv sync --group dev
uv run python -m sem_hunt.survey --dry-run --out traces/survey-dry
uv run python -m sem_hunt.survey --specimen asic --seed 1 --out traces/survey-asic-1
```

## Results

Fill after first live outing: measured AABB, pitch (or uncertain), candidate count, notes on false positives. Until then leave blank — do not invent numbers.
