# Phase 0b / dry-run record — `try-hunt-particle-find` (FakeSEM)

Date: 2026-12-14. Offline precursor only. **Live gate is Phase 1 sandbox validation** — see [phase1-sandbox-review.md](phase1-sandbox-review.md). Do not treat this file as permission to start live practice challenges.

## Exit criteria (dry-run)

| Criterion | Result |
| --- | --- |
| `uv sync` + dry-run green | **pass** — `uv sync --group dev`; 15 pytest; dry-run `ok: true` |
| `--ping` reaches twin | **pass** — `v1.15.0`, `registration: invite`, sandbox true (needs User-Agent) |
| Live practice connect | **deferred** — moved to Phase 2 after Phase 1 sandbox |
| Image-based policy (not planted coords) | **pass** on FakeSEM — `BlobHuntPolicy` |
| Trace JSONL | **pass** — `traces/phase1-dry.jsonl` (~19 events) |
| Practice-only (`try-hunt-*`) | **pass** — scored IDs refused by CLI |

## What worked

- Gaia-style PM layer: `AGENTS.md`, `milestones.md`, submission templates.
- `uv` env + optional `--group live` installs vendored `semtwin` 0.3.0.
- `BlobHuntPolicy`: survey/refine using image blob stats + `pixel`/`hfw` → stage; FakeSEM projects particle into FOV so dry-run is meaningful.
- Dry-run answer ≈ planted truth within 2 µm tolerance (`ok: true`).

## What did not / blocked

- **No operator key** — live work deferred to Phase 1 (sandbox validate) then Phase 2 (practice).
- Live particle appearance / autofocus / locked actions **unverified** on the real twin.

## Failure modes to watch on first live practice challenge (Phase 2)

- Sign of stage↔image axes (may need flip on real twin).
- `autoFocus` / actions locked in practice.
- Brightness-threshold misses — **retired** with `BlobHuntPolicy` (2026-12-15). Current locate is Claude (`staged-vision` or `vision`).
- Action budget if survey grid is large.

## Resume path (after Phase 1 sandbox OK)

```bash
uv sync --group dev --group live
# SEMTWIN_KEY already validated via sem_hunt.validate
uv run python -m sem_hunt.practice --live --task try-hunt-particle-find \
  --trace traces/phase2-live-particle-find.jsonl
```

Log the burn in [challenges/attempt-ledger.md](challenges/attempt-ledger.md).

## Current code (2026-12-15)

The pass row above records the 2026-12-14 FakeSEM run. `BlobHuntPolicy` (brightness threshold) is retired. Image locate is Claude: default `--engine staged-vision`, or `--engine vision` (`VisionHuntPolicy`). Dry-run uses `mock_planted_vision`. The resume command above takes the default engine.
