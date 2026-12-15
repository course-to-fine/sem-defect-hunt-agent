# DC-002 — Instrument SNR controls (dwell, spot, res, ROI)

Date: 2026-12-14. Status: **provisional**.

Index: [README.md](README.md). Related: [DC-001](DC-001-frame-denoise.md) · [DC-003](DC-003-hv-detector-wd.md). Spine cluster G: [valency-literature.md](../valency-literature.md).

## Context

Sandbox + practice `try-hunt-*` · survey / locate / measure. Scoring clock **600 s**. Denoise is not only post-processing: **beam and scan settings** change SNR before any stack.

## Choice

| Lane | Control policy |
| --- | --- |
| Coarse survey | Short **dwell**, moderate **spot**, lower **`res`** and/or **`reduced`** for fast frames |
| Fine locate / measure | Raise **dwell** (single pass) and/or short **median stack**; keep **spot** from bloating the probe; full `1024x768` when needing ≥15 px features |
| Always | Manual **focus/stig** (autos locked on challenges); do not lean on brightness/contrast as “SNR” |

**Confirmed writable** on practice `try-hunt-particle-find` (not in `locked`): `dwell`, `spot`, `hv`, `res`, `reduced`, `rsize`, `brightness`, `contrast`, `mag`, `focus`, …  
**Locked:** autos (`autoFocus`, `autoStig`, `autoCB`, …) plus `specimen` / `seed` / load-unload family (read live `challenge.locked`).

Sandbox ranges (live schema 2026-12-14): `dwell` $\in [10^{-7}, 10^{-5}]\,\mathrm{s}$; `spot` $\in [1,10]$; `res` discrete down to `16x12`; `reduced` + `rsize` 10–60%.

## Hard numbers

Sandbox MEMS seed 1, mag 800, same session (`traces/control-snr/`, gitignored). Lower `highpass_std` ≈ less grain (structure still present — proxy only).

| Case | `frameTime` (s) | $n$ | est. instrument (s) | `highpass_std` | Notes |
| --- | --- | --- | --- | --- | --- |
| baseline (`dwell`≈1 µs) | 1.30 | 1 | 1.30 | 3894 | Default |
| `dwell` 0.2 µs | 0.53 | 1 | 0.53 | 11276 | Fast / noisy |
| `dwell` 5 µs | 2.07 | 1 | 2.07 | 2410 | Strong single-frame win |
| `dwell` 9 µs (max) | 2.35 | 1 | 2.35 | 1912 | Diminishing return |
| `spot` 1 | 1.30 | 1 | 1.30 | 6255 | Noisier, sharper probe |
| `spot` 7 | 1.30 | 1 | 1.30 | 1687 | Quieter; blur risk |
| `res` 512×384 | 0.325 | 1 | 0.325 | 2670 | Survey speed |
| `res` 256×192 | 0.081 | 1 | 0.081 | 1979 | Very cheap frames |
| stack 8× median @ 1 µs | 1.30 | 8 | **10.4** | 1571 | Best grain; expensive |
| dwell 5 µs + stack 4 | 2.07 | 4 | **8.3** | 1297 | Quietest; still costly |
| `reduced` 25% | 0.081 | 1 | 0.081 | 2483 | ROI clock win |

**Budget read:** one **long-dwell** frame (~2 s) beats baseline grain and costs ~⅕ of an 8-frame stack (~10 s). Stacking remains useful after ROI / when dwell is already high.

## Biases / residual uncertainty

- **Spot vs resolution.** Larger spot lowers grain but widens the probe — can smear sub-µm defects (gap particle, track crack).
- **Dwell vs charge/dose.** Longer dwell raises dose per pixel; may charge or damage (literature + twin dose term if `dose_ref` set).
- **Low `res` / reduced.** Fast survey can miss or undersample features vs the ≥15 px acceptance rule until mag/`res` restored.
- **Brightness/contrast.** Display mapping ≠ electron SNR; autos locked — manual CB is for visibility, not metrology truth.
- **HV.** Systematic HV / detector / WD A/B → [DC-003](DC-003-hv-detector-wd.md) (`traces/control-hv/`).
- **Proxy limits.** `highpass_std` is not calibrated SEM SNR; use for relative ranking only (`snr_proxy` ≠ unbiased size).

## Alternatives considered

| Lever | Keep / defer | Note |
| --- | --- | --- |
| Increase `dwell` for fine frames | **Keep** | Best cost/SNR in this A/B vs multi-frame at default dwell |
| Multi-frame median stack (DC-001) | **Keep** | After ROI or with moderate dwell; soft-cap ~5% of 600 s |
| Lower `res` / `reduced` for survey | **Keep** | Hierarchical explore (cluster B) |
| Raise `spot` for SNR | **Use sparingly** | Fine-defect blur bias |
| HV / detector / WD | **See DC-003** | Contrast mechanism; not primary SNR lever vs dwell |
| Spatial/ML denoise | **Defer** for measure | DC-001 |

## Valency tags

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| Fixed acquisition-time budgets force dwell / sampling tradeoffs in SEM | `1801.04085` | `historic_confirm` | Matches contest clock |
| SEM SNR depends on dose, detector, scan parameters | `2510.07886` | `historic_confirm` | Review context |
| Selective / coarse-then-fine beats dense high-res everywhere | `2101.02746` | `historic_confirm` | `res` / `reduced` ladder |
| Bracara dwell-vs-stack Pareto under 600 s is published | — | `literature_gap` | Local A/B only |
| Practice locks autos but not dwell/spot/res | Live `challenge.locked` | `competition_constraint` | Re-read per task |

## Design card (rule)

**Agents:** Survey with short dwell + lower `res`/`reduced`; for commit frames prefer **longer dwell** before burning a large full-FOV stack; stack (DC-001) after ROI or when dwell is already high; keep spot moderate on fine defects; never treat CB or ML denoise as measure truth.

**Conflation to avoid:** “Lowest `highpass_std`” ≠ best contest score if the probe is too fat or the clock is gone.
