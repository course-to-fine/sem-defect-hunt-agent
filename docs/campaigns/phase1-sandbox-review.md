# Phase 1 review — live sandbox API validation

Date: 2026-12-14. **HARD STOP** after this note — do not start Phase 2 (live practice challenges) until human OK.

Unscored sandbox only (`Client.session()` / `POST /v1/sessions`). Do **not** call `Client.start(challenge)`, `submit`, or give-up.

Visual report (embedded frames, gitignored): [`traces/phase1-sandbox/report.md`](../../traces/phase1-sandbox/report.md).

Dry-run precursor: [phase0b-dry-run-review.md](phase0b-dry-run-review.md). Clock: [milestones.md](milestones.md).

## Exit criteria

| Criterion | Result |
| --- | --- |
| `SEMTWIN_KEY` in local `.env` | **pass** (gitignored; sourced from local notes) |
| `uv sync --group dev --group live` | **pass** |
| `--ping` reaches twin | **pass** — v1.15.0 |
| `sem_hunt.validate` open → set → wait/acquire → close | **pass** |
| Trace `traces/phase1-sandbox*.jsonl` | **pass** — `traces/phase1-sandbox-particle-frame.jsonl` |
| Frame grab for analysis | **pass** — `traces/sandbox-particle-find-frame.png` (1024×768 uint16) |
| `uv run pytest -m live` | **pending** (optional follow-up) |
| No challenge start / submit | **pass** — probe-only for `try-hunt-particle-find` |

## Commands

```bash
uv sync --group dev --group live
# SEMTWIN_KEY in gitignored .env only
uv run python -m sem_hunt.practice --ping
uv run python -m sem_hunt.validate \
  --probe-challenge try-hunt-particle-find \
  --save-frame traces/sandbox-particle-find-frame.png \
  --trace traces/phase1-sandbox-particle-frame.jsonl
uv run pytest -m live
```

## What worked

- Auth: operator **Brent**, team **CoarseToFine**, competition `sem-defect-hunt` open.
- Read-only probe of `try-hunt-particle-find` (title/brief/specimen hint) without `start`.
- Sandbox: 45 controls / 22 actions; stage nudge + acquire; PNG saved under `traces/` (gitignored).
- Closing leftover sandbox sessions clears `429` session_limit.
- Multi-frame denoise (`sem_hunt.imaging`): 8× median stack on `mems` seed 1 → ~10.4 s instrument (`frameTime` 1.3 s), `snr_proxy` ≈ 2.8; soft-capped at 5% of scoring 600 s (~30 s). Compare `traces/sandbox-mems-stack8-median.png` vs `-single.png`. Honesty card: [DC-001-frame-denoise.md](../research/decision-cards/DC-001-frame-denoise.md).

## What did not / blocked

- Challenge metadata `specimen: "varies"` is not a loadable sandbox key — open default specimen instead (or pick from schema options).
- At most one sandbox per operator; always `close` before re-open.

## Go / no-go for Phase 2

| | |
| --- | --- |
| **Go (after human OK)** | Key + sandbox control proven; ready for one careful `try-hunt-particle-find` when approved |
| **No-go until OK** | Do not open practice or scored challenges yet |

## Notes

- Sandbox is not a practice run or submit — do not log in [attempt-ledger.md](challenges/attempt-ledger.md).
- List/probe challenges read-only is fine; never `start`.
