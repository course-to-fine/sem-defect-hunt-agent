# Claude Code handoff — CoarseToFine / SEM Defect Hunt

@AGENTS.md

This repo was scaffolded and researched in **Cursor**. Use **Claude Code** to polish demo reliability, honest summary framing, and agent UX — not prize chasing.

## Before you change code

Read in order:

1. [`AGENTS.md`](AGENTS.md) — hard rules, SoT table, env (`uv`)
2. [`docs/campaigns/milestones.md`](docs/campaigns/milestones.md) — phase gates (status SoT; no scored challenges until Phase 4)
3. [`docs/campaigns/mlm3-hackathon.md`](docs/campaigns/mlm3-hackathon.md) — deadline + deliverables scrape
4. [`docs/research/playing-field.md`](docs/research/playing-field.md) — modes glossary; practice vs scored challenges
5. [`docs/research/twin-api.md`](docs/research/twin-api.md) — official HTTP/WS digest (do not invent OpenAPI)
6. [`docs/research/submission-claims.md`](docs/research/submission-claims.md) — what we will / won’t claim

Then verify:

```bash
uv sync --group dev
uv run pytest
uv run python -m sem_hunt.practice --dry-run --task try-hunt-particle-find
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

## After Phase 1 (sandbox done)

Phase 1 sandbox validate is **done** — see [milestones.md](docs/campaigns/milestones.md) and [phase1-sandbox-review.md](docs/campaigns/phase1-sandbox-review.md). Do **not** start practice challenges until Phase 2 (human OK).

Demo / re-check (sandbox only; no challenge start):

```bash
uv sync --group dev --group live
# SEMTWIN_KEY already in local .env
uv run python -m sem_hunt.practice --ping
uv run python -m sem_hunt.validate --trace traces/phase1-sandbox-particle-frame.jsonl
uv run pytest -m live
```
