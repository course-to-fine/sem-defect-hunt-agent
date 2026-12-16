# Claude Code handoff — CoarseToFine / SEM Defect Hunt

@AGENTS.md

This repo was scaffolded and researched in **Cursor / Grok Build**. Use **Claude Code** to polish demo reliability, honest summary framing, and agent UX — not prize chasing.

Project skills are the same files Grok Build loads. Claude Code discovers them via [`.claude/skills/`](.claude/skills/) (symlinks to [`.cursor/skills/`](.cursor/skills/)). Prefer artifact close-out: operator-status lines while a run is live, and `report.md` / `campaign_report.md` before declaring done. Ask a human only for irreversible twin actions (milestones phase gates, `--restart`, scarce submit). Harness + campaign assessment: [docs/campaigns/agentic-harness-assessment.md](docs/campaigns/agentic-harness-assessment.md).

## Before you change code

Read in order:

1. [`AGENTS.md`](AGENTS.md) — hard rules, SoT table, env (`uv`)
2. [`docs/campaigns/milestones.md`](docs/campaigns/milestones.md) — phase gates (status SoT; no scored challenges until Phase 4)
3. [`docs/campaigns/mlm3-hackathon.md`](docs/campaigns/mlm3-hackathon.md) — deadline + deliverables scrape
4. [`docs/research/playing-field.md`](docs/research/playing-field.md) — modes glossary; practice vs scored challenges
5. [`docs/research/twin-api.md`](docs/research/twin-api.md) — official HTTP/WS digest (do not invent OpenAPI)
6. [`docs/research/submission-claims.md`](docs/research/submission-claims.md) — what we will / won’t claim

Then verify (offline, no secrets):

```bash
make smoke
```

## Split of labor

| Owner | Owns |
| --- | --- |
| **Cursor** (done / ongoing) | Research SoT, PM milestones, scaffold, dry-run, Phase 1 sandbox validate |
| **Claude Code** (polish) | Demo reliability, clear README/summary, small agent UX fixes, Valency usefulness narrative |

## Polish goals

1. Fill [templates/summary.md](templates/summary.md) with an honest closed-loop instrument story (problem → approach → results → limits).
2. Harden practice UX: `uv run`, clear errors, traces under `traces/` for demo.
3. One tight **Valency → design** paragraph (usefulness, not search count).
4. **Do not** open scored `hunt-*` tasks; **do not** invent OpenAPI behavior; respect Phase gates in milestones.
5. Prefer small diffs; keep [phase1-sandbox-review.md](docs/campaigns/phase1-sandbox-review.md) and freeze rules intact.

## Phase clock

Follow [milestones.md](docs/campaigns/milestones.md). Phase 1 sandbox validate is **done**. Phase 2 practice on `try-hunt-particle-find` is **current**. Scored `hunt-*` stays frozen until Phase 4. Do not open a challenge the milestones still gate.

Demo / re-check (sandbox only; no challenge start):

```bash
uv sync --group dev --group live
# SEMTWIN_KEY already in local .env
uv run python -m sem_hunt.practice --ping
uv run python -m sem_hunt.validate --trace traces/phase1-sandbox-particle-frame.jsonl
uv run pytest -m live
```
