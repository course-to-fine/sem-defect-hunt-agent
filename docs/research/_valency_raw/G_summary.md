# Cluster G summary — acquisition SNR / denoise

Date: 2026-12-14 (Valency re-run). Tool: [`scripts/valency_mcp_bridge.py`](../../../scripts/valency_mcp_bridge.py) → Valency MCP (arXiv). Earlier arXiv-API-only dumps (`G_frame_avg.json`, etc.) are superseded for tagging by `G_valency_*.json`.

## Connectivity

| Check | Result |
| --- | --- |
| `list_sources` | **ok** — 9 sources; arXiv enabled (`G_valency_list_sources.json`) |
| Auth | Project `mcp-auth.json` (never commit) |

## Queries (Valency)

| Dump | Query (abbrev.) | $n$ hits |
| --- | --- | --- |
| `G_valency_frame_avg.json` | SEM frame averaging dwell time noise reduction | 8 |
| `G_valency_spatial.json` | SEM BM3D / NLM / denoise / metrology | 8 |
| `G_valency_dose.json` | dose fractionation multi-frame drift | 6 |
| `G_valency_dwell_budget.json` | title: fixed budget of dwell time… | hit `1801.04085` |
| `G_valency_snr_review.json` | title: SNR in SEM comprehensive review | hit `2510.07886` |

## Keepers (≤8)

| arXiv | Role for DC-001 | Tag lean |
| --- | --- | --- |
| `1801.04085` Fixed dwell-time budget in SEM | How to spend limited acquisition time (dwell vs frames / sampling) under a hard clock | `historic_confirm` |
| `2510.07886` SNR in SEM review | Broad SEM SNR / noise formation context | `historic_confirm` |
| `2101.02746` Learning-guided SEM | Selective / hierarchical acquisition under budget (also cluster B) | `historic_confirm` |
| `2410.23390` SEM drift correction (RCC) | Multi-frame stacks need drift handling or blur | `consistent_nuance` |
| `0910.0213` Real-time charged-particle image composition | Correlated multi-frame composition lineage | `consistent_nuance` |
| `2208.14256` PnP denoise for particle-beam micrographs | Spatial/PnP denoise exists; not automatic metrology SoT | `consistent_nuance` |
| `2310.14815` DL denoise + roughness metrology | Spatial/DL denoise can change extracted measures | `consistent_nuance` |
| `2604.20558` Multi-frame STEM drift compensation | Live multi-frame + drift (STEM; nuance for SEM stacks) | `consistent_nuance` |

## Design lean (for Decision Card)

- Full-frame stack is a **classic** SNR tool, not automatically best under **600 s**.
- Prefer **short median stacks**; hunt-loop: **ROI stack after coarse localize**.
- Dwell-vs-multi-frame is an explicit SEM budget question (`1801.04085`) — confirm twin dwell writability before changing defaults.
- Do **not** use uncalibrated spatial/DL denoise as the measure-task truth path.
- Sparse / learning-guided acquisition (B) remains the larger budget story.
