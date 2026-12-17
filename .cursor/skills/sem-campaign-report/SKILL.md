---
name: sem-campaign-report
description: >-
  Writes plaintext markdown campaign reports for survey mosaics, adversity
  trials, and repeated measure series (outcome counts plus the accepted
  median, scatter, and standard error). Default close-out after those runs:
  write report.md or campaign_report.md before declaring done. Also use when
  regenerating a report or replacing review.html.
---

# SEM campaign markdown reports

Code: [`src/sem_hunt/report.py`](../../../src/sem_hunt/report.py).  
Style: dollar math and thin-space units (same convention as campaign docs).  
Ops docs: [sandbox-survey.md](../../../docs/campaigns/sandbox-survey.md), [sandbox-adversity.md](../../../docs/campaigns/sandbox-adversity.md).

Interactive `review.html` is **retired**. Do not regenerate HTML review UIs.

## When to use

Write the report before declaring the run done. Do not wait for the operator to ask, and do not pause for an interactive PNG review.

- After a survey / mosaic / detect / vision run under `traces/`
- After an adversity trial or campaign (`staged-vision` or `vision`)
- After a particle-find sandbox campaign (same adversity layout)
- After Phase 1 sandbox validation frames (manual `traces/phase1-sandbox/report.md` beside PNGs)
- After a practice burn whose out-dir has no `map.json` / `result.json`: write a short `report.md` by hand (status line, `early_abort` or submit outcome, attempts, link to the JSONL). Do not invent a survey CLI target
- After a repeated measure series: state the four outcome counts from [sem-try-hunt-campaign](../sem-try-hunt-campaign/SKILL.md) (miss, gate fail, gate pass far from the cluster, gate pass with the cluster), then the accepted median, the sample standard deviation of those accepted lengths, and the standard error of the mean. The standard deviation of every returned length is the spread of mistakes.

Phase 1 / loose sandbox frames have no `map.json` — write `report.md` by hand (embed reps, link JSONL); do not invent a survey CLI target.

## CLI

```bash
# Survey run (map.json + tiles/)
uv run python -m sem_hunt.report traces/survey-mems-mosaic-bse_15kv
uv run python -m sem_hunt.report traces/survey-mems-mosaic --rebuild-overview

# Adversity trial or campaign root
uv run python -m sem_hunt.report traces/adversity-try-hunt-gap-particle-<utc>/trial-000-seed1
uv run python -m sem_hunt.report traces/adversity-try-hunt-gap-particle-<utc>
```

Compatibility shim: `sem-hunt-survey-review` still works but only writes `report.md`.

## Report contract

| Target | Output | Embed | Link |
| --- | --- | --- | --- |
| Survey (`map.json`) | `report.md` | `overview.png`, ≤4 rep tiles, optional vision/detect mosaic highlight | `tiles/`, vision/, detect/ |
| Adversity trial (`result.json`) | `report.md` | start/end frames; coarse + refine when `staged/` exists | `staged/` (staged-vision), JSON/JSONL |
| Adversity campaign | `campaign_report.md` | — | per-trial `report.md` |

- Paths are **relative** to the report file (open from the run dir).
- **No** base64 embeds.
- Prefer BSE / `hires` / high-score tiles as representatives.
- Summarize existing `annotations.json` if present; do not reimplement browser annotate.

## Agent checklist

- [ ] Report sits next to the PNGs it embeds
- [ ] Representative images use `![alt](rel.png)`; collections are links only
- [ ] Math/units follow markdown-style (`$1200\,\mathrm{s}$`)
- [ ] No secrets in reports; traces stay gitignored
- [ ] Do not revive `review.html`
