---
name: sem-campaign-report
description: >-
  Writes plaintext markdown campaign reports for survey mosaics and adversity
  trials (embedded representative PNGs + links to full collections). Use when
  regenerating report.md / campaign_report.md, replacing review.html, or
  documenting a traces/ run for human review.
---

# SEM campaign markdown reports

Code: [`src/sem_hunt/report.py`](../../../src/sem_hunt/report.py).  
Style: [markdown-style](../../../../../.cursor/skills/markdown-style/SKILL.md) (dollar math, thin-space units).  
Ops docs: [sandbox-survey.md](../../../docs/campaigns/sandbox-survey.md), [sandbox-adversity.md](../../../docs/campaigns/sandbox-adversity.md).

Interactive `review.html` is **retired**. Do not regenerate HTML review UIs.

## When to use

- After a survey / mosaic / detect / vision run under `traces/`
- After an adversity trial or campaign (`staged-vision` or `vision`)
- After Phase 1 sandbox validation frames (manual `traces/phase1-sandbox/report.md` beside PNGs)
- When the operator asks for a human-readable campaign report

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
