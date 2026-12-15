# Decision Cards

Gaia-style honesty cards for **pipeline choices** in this contest repo.

In the Gaia handbook a **Sample Card** states parent, cuts, $N$, and biases (`\samplecard`), with an optional **Design / Proxy card** for the stated rule and conflations. Here “sample” already means **specimen**, so we use **Decision Card** for the same four-field pattern.

## Why

Every acquisition or processing choice can bias locate/measure answers (edge shift, size, pose, dose, clock). Cards force us to state the choice, a hard number, and residual uncertainty—before the agent silently inherits a default.

## Naming

`DC-NNN-slug.md` (example: [`DC-001-frame-denoise.md`](DC-001-frame-denoise.md)).

## Template

Copy into a new file:

```markdown
# DC-NNN — short title

Date: YYYY-MM-DD. Status: provisional | locked | superseded by DC-MMM.

## Context

Instrument lane (sandbox / practice / scored) · task class (locate / measure / survey).

## Choice

Method + parameters (what we actually do).

## Hard numbers

$n$, times, `snr_proxy`, budget fraction, trace/artifact paths (gitignored OK to cite).

## Biases / residual uncertainty

What this choice can distort; what we have not measured.

## Alternatives considered

| Method | Keep / defer | Note |
| --- | --- | --- |
| … | … | … |

## Valency tags

| Claim | Anchors | Tag | Rationale |
| --- | --- | --- | --- |
| … | … | `historic_confirm` / `consistent_nuance` / … | … |

## Design card (rule)

One sentence agents must follow. Conflations called out in one line.
```

## Field map (Gaia → here)

| Gaia Sample Card | Decision Card |
| --- | --- |
| Parent / selection | Instrument context + task class |
| Cuts | Chosen method + parameters |
| Retained $N$ | Hard number (frames, seconds, proxy) |
| Biases | Distortion / residual uncertainty |

Optional Design card = Gaia `\proxycard`: stated rule, conflations, second view + hard number.

## Index

| ID | Title | Status |
| --- | --- | --- |
| [DC-001](DC-001-frame-denoise.md) | Frame denoise / stacking | provisional |
| [DC-002](DC-002-instrument-snr-controls.md) | Instrument SNR controls (dwell, spot, res, ROI) | provisional |
| [DC-003](DC-003-hv-detector-wd.md) | HV / detector / WD operating point | provisional |

## Related

- Operator primer: [sem-operator-controls.md](../sem-operator-controls.md)
- Valency spine: [valency-literature.md](../valency-literature.md) (clusters G/H)
- Budgets: [playing-field.md](../playing-field.md)
- Code: [`src/sem_hunt/imaging.py`](../../../src/sem_hunt/imaging.py)
- Gaia pattern: `gaia-data-science` handbook `\samplecard` / `\proxycard` (STYLE.md)
