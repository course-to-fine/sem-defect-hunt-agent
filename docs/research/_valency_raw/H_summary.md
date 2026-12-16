# Cluster H summary — SEM operation / imaging practice

Date: 2026-12-14. Refreshed 2026-12-15. Tool: [`scripts/valency_mcp_bridge.py`](../../../scripts/valency_mcp_bridge.py) → Valency MCP (arXiv). Primer: [sem-operator-controls.md](../sem-operator-controls.md). Card: [DC-003](../decision-cards/DC-003-hv-detector-wd.md). Lab note: [lab-notes.md](../../campaigns/lab-notes.md).

## Connectivity

| Check | Result |
| --- | --- |
| `list_sources` | **ok** — 9 sources (`H_list_sources.json`) |
| Auth | Project `mcp-auth.json` (never commit) |

## Queries (Valency)

| Dump | Query (abbrev.) | $n$ hits |
| --- | --- | --- |
| `H_low_kv.json` | SEM low-kV accelerating voltage semiconductor | 8 |
| `H_wd_detector.json` | WD / focus / stig / ETD / BSE | 8 |
| `H_2409_06833.json` | title search (defect survey) | 5 (incl. `2409.06833`) |
| `H_defect_survey.json` | SEM defect DL survey semantic | 6 |

Cross-use from cluster G (not re-dumped): dwell budget `1801.04085`; SNR review `2510.07886`.

## Digest — `2409.06833`

**Title.** *Scanning Electron Microscopy-based Automatic Defect Inspection for Semiconductor Manufacturing: A Systematic Review* (arXiv `2409.06833`).

**What it teaches.** Systematic review of **offline** automatic defect inspection algorithms on SEM images for semiconductor manufacturing (103 papers after screening, Jan 2024): task taxonomy, evaluation, deep-learning vs classical CV for inspection on already-acquired frames.

**What it does *not* teach.** How to set **column knobs** (accelerating voltage / HV, working distance, dwell, detector channel, stig) on a live SEM or contest twin. Perception-head literature ≠ operator-control literature. Keep under cluster C for CV; cite here only to bound the gap.

**Tag lean.** `historic_confirm` for “SEM defect CV surveys exist”; `literature_gap` for “published contest-twin HV/detector policy under 600 s.”

## Keepers (≤8)

| arXiv | Role for operator control / DC-003 | Tag lean |
| --- | --- | --- |
| `2304.12999` LVSEM contrast on CNT/SiO₂/Si | Low-kV imaging / contrast mechanism motivation | `consistent_nuance` |
| `2212.02964` Photoelectron gun / low-voltage imaging | Low-kV surface imaging importance (instrument R&D) | `consistent_nuance` |
| `2610.11414` Autocorr beam-shape SEM | Focus / stig / beam-shape optimization (also A) | `historic_confirm` |
| `2008.01917` SE counting / DQE | Detector / secondary-electron SNR context | `consistent_nuance` |
| `1801.04085` Fixed dwell-time budget | Acquisition-time spend (also G) | `historic_confirm` |
| `2510.07886` SEM SNR review | Dose / detector / scan SNR (also G) | `historic_confirm` |
| `2409.06833` SEM defect inspection survey | Offline CV — **not** knob policy; bounds gap | `historic_confirm` (CV) / gap (controls) |
| Thermo semiconductor SEM imaging page | Vendor low-kV + detector practice | product fact (not arXiv) |

## Design lean (for Decision Card / primer)

- Prefer **lower HV** for small / surface-sensitive locate when contrast allows (Thermo lean + LVSEM keepers); survey at **moderate** HV first.
- Default **ETD** for topography defects; switch **BSE** when Z-contrast (shorts/opens / materials) clearly helps.
- Set **WD / focus / stig** before long dwell or stacks (autos locked on challenges).
- Do not treat `2409.06833` as an operating-point cookbook.
- Sandbox review of material-contrast defects opens the BSE mosaic first and keeps ETD for relief ([lab-notes.md](../../campaigns/lab-notes.md)). That order is a local observation. The hunt survey default remains DC-003.

## Refresh 2026-12-15

`list_sources` ok (`CH_list_sources.json`). Queries: `H_refresh_low_kv.json`, `H_refresh_bse_etd.json`.

| Dump | Query (abbrev.) | Confidence | What changed |
| --- | --- | --- | --- |
| `H_refresh_low_kv.json` | low accelerating voltage, surface defect contrast | ambiguous | Top hit is still `2304.12999`. No new keeper. |
| `H_refresh_bse_etd.json` | backscattered vs secondary electron contrast | ambiguous (top similarity $\approx 0.76$) | Channelling, forescatter, SE counting (`2111.01862`), magnetic domains. Not an ETD/BSE knob recipe. Tags unchanged. |

SE versus BSE stays on the 2026-12-14 anchors (twin models, `2008.01917`, Thermo ETD vs CBS). The MEMS mosaic preference is not a literature tag.
