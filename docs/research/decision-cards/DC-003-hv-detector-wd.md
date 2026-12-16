# DC-003 — HV / detector / WD operating point

Date: 2026-12-14. Status: **provisional**.

Index: [README.md](README.md). Related: [DC-002](DC-002-instrument-snr-controls.md) · [sem-operator-controls.md](../sem-operator-controls.md). Spine cluster H: [valency-literature.md](../valency-literature.md).

## Context

Sandbox + practice `try-hunt-*` · survey / locate. Practice-writable: `hv`, `detector`, `wd`, `focus` (autos locked on challenges). Twin `hv` unit is **volts** (schema 2026-12-14: $1000$–$30000\,\mathrm{V}$); detectors `etd` | `bse` | `inlens` | `lvd`.

## Choice

| Lane | Operating point |
| --- | --- |
| Survey | **Moderate HV** (~15 kV / `hv=15000`), **`detector=etd`**, short dwell / lower res per [DC-002](DC-002-instrument-snr-controls.md) |
| Small / surface-sensitive locate | Prefer **lower HV** (~5 kV) when contrast still readable (Thermo low-kV lean) |
| Materials / Z-contrast (shorts, metals) | Switch **`detector=bse`** (or try `inlens`/`lvd` if ETD/BSE fail) |
| Before long dwell / stacks | Set **`wd` / `focus` / stig** (autos locked) |

## Hard numbers

Sandbox MEMS seed 1, mag 800, `dwell` 1 µs, same session (`traces/control-hv/`, gitignored). `frameTime` ≈ 1.30 s all cases. Lower `highpass_std` ≈ less grain (proxy only); **mean/std** track brightness/contrast change with channel and kV.

| Case | `hv` (kV) | detector | `highpass_std` | mean | Notes |
| --- | --- | --- | --- | --- | --- |
| `hv_5kv_etd` | 5 | etd | 4818 | 19287 | Grainier ETD; surface lean |
| `hv_15kv_etd` | 15 | etd | 3875 | 17354 | Survey default |
| `hv_25kv_etd` | 25 | etd | 3678 | 17855 | Quietest ETD grain; deeper interaction risk |
| `hv_5kv_bse` | 5 | bse | 4237 | 15465 | Weak BSE signal at low kV |
| `hv_15kv_bse` | 15 | bse | 4961 | 28755 | Brighter BSE; different contrast |
| `hv_25kv_bse` | 25 | bse | 5009 | 37760 | Strongest mean; Z/materials lean |
| `hv_15kv_etd_defocus` | 15 | etd | 4317 | — | `focus` +1 mm vs 0.0112 m; softer / noisier proxy |

**Budget read:** HV/detector swaps cost **one `set` action** each and do not change `frameTime` at fixed dwell/res — cheap vs stacks. Focus/WD mis-set hurts more than kV for locate sharpness.

## Biases / residual uncertainty

- **Interaction volume / bleed-through.** Higher HV can wash small surface defects (Thermo lean; twin empirical only).
- **Charging / dose.** Low-kV + insulator specimens may charge; not fully characterized here.
- **Detector mismatch.** BSE can hide topography particles/cracks; ETD can miss pure Z shorts/opens.
- **Focus before fine.** Defocus raises grain proxy and blurs edges — align before long dwell ([DC-002](DC-002-instrument-snr-controls.md)).
- **Proxy limits.** `highpass_std` / mean ≠ calibrated contrast or defect detectability.
- **Not a Thermo column.** Apreo/Verios/Quattro practice is vendor advice, not API calibration ([submission-claims.md](../submission-claims.md)).

## Alternatives considered

| Lever | Keep / defer | Note |
| --- | --- | --- |
| Survey @ ~15 kV ETD | **Keep** | Default ladder step |
| Lower HV for small surface defects | **Keep** | When ETD contrast allows |
| BSE for Z-contrast tasks | **Keep** | Task-conditioned |
| `inlens` / `lvd` | **Defer** | Try if ETD/BSE fail; not in this A/B |
| HV as primary SNR lever | **Defer** | Prefer dwell/spot/res ([DC-002](DC-002-instrument-snr-controls.md)); HV changes contrast mechanism |

## Valency tags

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| Low-kV helps surface / small-feature SEM | `2304.12999`; `2212.02964`; Thermo SEM imaging page | `consistent_nuance` / product fact | Motivates lower-HV lane |
| Focus/stig before fine acquisition | `2610.11414`; cluster A | `historic_confirm` | Autos locked |
| Offline SEM defect surveys ≠ knob policy | `2409.06833` | `literature_gap` (controls) | Cluster H digest |
| Optimal Bracara HV/detector under 600 s published | — | `literature_gap` | This A/B only |
| `hv`/`detector` writable on practice | Live `challenge.locked` / schema | `competition_constraint` | Re-read per task |

## Design card (rule)

**Agents:** Survey at **~15 kV ETD**; for small surface defects drop HV when contrast holds; use **BSE** only when Z-contrast clearly helps; **focus/WD/stig before** long dwell or stacks. Do not treat Thermo product names as the twin API.

Mosaic review order (open `bse_15kv` first for material-contrast defects) is a qualitative look in [lab-notes.md](../../campaigns/lab-notes.md). It does not change this hunt survey default.

**Conflation to avoid:** Quietest `highpass_std` at high HV ≠ best locate if interaction volume hides the defect.
