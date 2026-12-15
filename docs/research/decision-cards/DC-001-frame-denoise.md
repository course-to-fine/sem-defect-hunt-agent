# DC-001 — Frame denoise / stacking

Date: 2026-12-14. Status: **provisional**.

Index: [README.md](README.md). Spine: [valency-literature.md](../valency-literature.md) cluster G. Code: [`imaging.py`](../../../src/sem_hunt/imaging.py).

## Context

Sandbox / practice / scored lanes · task classes **survey**, **locate**, and **measure**. Scoring wall-clock is **600 s** ([playing-field.md](../playing-field.md)). Single SEM frames show grain and impulse spikes; naive “one frame = truth” biases detectors and metrology.

## Choice

| Lane | Method | Parameters |
| --- | --- | --- |
| Sandbox survey | Full-frame stack + reduce | Default **median**; $n$ small (e.g. 4–8); soft-cap $\sim 5\%$ of 600 s ($\approx 30\,\mathrm{s}$) |
| Hunt loop (practice/scored) | Prefer **ROI / reduced-area stack after coarse localize** | Same combine; fewer full FOV stacks |
| Measure answers | Stack only; **no** uncalibrated spatial/DL denoise as the SI truth path | Size/edge bias |

Implementation today: `acquire_stack` / `combine_stack` in [`imaging.py`](../../../src/sem_hunt/imaging.py); CLI `--frames` / `--combine` on `sem_hunt.validate`.

## Hard numbers

Live Bracara sandbox (2026-12-14), specimen `mems`, seed 1, **median** stack:

| Quantity | Value |
| --- | --- |
| $n$ frames | 8 |
| `frameTime` | $1.3\,\mathrm{s}$ |
| Estimated instrument time | $10.4\,\mathrm{s}$ ($\approx 1.7\%$ of scoring 600 s) |
| `snr_proxy` (highpass std ratio) | $\approx 2.8$ |
| Artifacts (gitignored) | `traces/sandbox-mems-stack8-median.png` vs `-single.png` |

## Biases / residual uncertainty

- **Drift / motion.** Multi-frame mean/median assumes a static scene. Uncorrected stage/beam drift blurs edges and shifts centroids (locate/measure bias). Cryo multi-frame literature makes the same point for beam-induced motion (`1504.00947`, nuance).
- **Median vs signal spikes.** Median resists salt-and-pepper noise but can attenuate thin bright features that are real.
- **Clock steal.** Full-frame $n\times\mathrm{frameTime}$ competes with focus, survey, and submit under 600 s / 150 actions.
- **Dose / charging / heat.** Fast frames + average can reduce charging vs one long dwell (lab SEM practice); longer dwell still trades heat/charge (`2412.03361`). Twin may lock dwell — confirm live `schema`, do not invent OpenAPI.
- **Spatial / DL denoise.** Zero instrument time, but can shift edges and change roughness/size extracts (`2310.14815`, `2505.08843`) — unsafe as default measure truth.
- **Measured since:** dwell / spot / `res` / reduced A/B on this twin — [DC-002](DC-002-instrument-snr-controls.md) (`traces/control-snr/`).
- **Still not measured.** Registered (drift-corrected) stacks; HV sweep; charging under long dwell.

## Alternatives considered

| Method | Keep / defer | Note |
| --- | --- | --- |
| Full-frame mean/median stack | **Keep** (survey / short stacks) | Historic SEM SNR tool; not free under 600 s |
| Longer dwell (single pass) | **Keep** — see [DC-002](DC-002-instrument-snr-controls.md) | Writable on practice; MEMS A/B: ~2 s long dwell ≫ grain of default 1.3 s frame, cheaper than 8× stack |
| ROI / reduced-area stack after coarse find | **Keep** (hunt-loop preference) | Better budget fit; needs localization first |
| Spatial only (TV / NLM / bilateral) | **Defer** for measure; optional locate assist | Edge/size bias risk |
| Deep denoise | **Out of scope** until FakeSEM+sandbox calibrated | Hallucination / silent metrology bias |
| Sparse / learning-guided scan | **Keep** (cluster B; larger strategy) | Fewer pixels beats dense full-frame stacks for search |

## Valency tags

Cluster G dumps: [`_valency_raw/G_summary.md`](../_valency_raw/G_summary.md) (`G_valency_*.json` via [`scripts/valency_mcp_bridge.py`](../../../scripts/valency_mcp_bridge.py)).

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| Limited SEM acquisition time forces a dwell / sampling / noise tradeoff | Fixed dwell budget SEM `1801.04085`; SNR review `2510.07886` | `historic_confirm` | Matches 600 s thinking |
| Multi-frame integration reduces uncorrelated SEM noise on a static scene | Lab SEM practice; composition `0910.0213` | `historic_confirm` | Standard instrument SNR lever |
| Under a hard time/dose budget, selective / hierarchical acquisition beats dense full-FOV stacks | Learning-guided SEM `2101.02746` | `historic_confirm` | Aligns with ROI stacks + cluster B |
| Unregistered multi-frame stacks blur under drift | SEM RCC drift `2410.23390`; STEM multi-frame drift `2604.20558` | `consistent_nuance` | Register or keep $n$ small / ROI |
| Spatial or deep denoise can change extracted metrology | DL roughness `2310.14815`; PnP particle-beam `2208.14256` | `consistent_nuance` | Do not use as measure SoT uncalibrated |
| Bracara-optimal $n$ / dwell under 600 s is quantified in a paper | — | `literature_gap` | Competition-specific; our MEMS 8-frame number is local evidence only |
| Soft-cap stack cost at ~5% of scoring clock | Contest budgets | `competition_constraint` | Rules, not literature |

## Design card (rule)

**Agents:** Prefer short **median** stacks for sandbox survey; raise **dwell** for fine single frames before large full-FOV stacks ([DC-002](DC-002-instrument-snr-controls.md)); in the hunt loop stack **after** coarse localization (ROI when available); never treat uncalibrated spatial/ML denoise as the measure-task answer; keep stack cost $\ll$ scoring 600 s (default soft-cap ~5%).

**Conflation to avoid:** “Higher `snr_proxy`” ≠ “unbiased diameter / crack centre.”
