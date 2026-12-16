---
name: sem-challenge-status
description: >-
  Queries the keyed twin leaderboard, challenge list, and scores/me for this
  operator's status on every try-hunt and hunt challenge (attempts left, score,
  open session, board row). When this skill runs, always relay the human-readable
  text table. Use for leaderboard standing, attempts left, or challenge status.
  Never starts, restarts, or submits a challenge.
---

# Challenge status

Code: [`src/sem_hunt/challenge_status.py`](../../../src/sem_hunt/challenge_status.py).  
HTTP: [twin-api.md](../../../docs/research/twin-api.md) (`GET /v1/leaderboard`, `GET /v1/challenges`, `GET /v1/scores/me`).

Read-only. Never call `start`, `restart`, `submit`, or `give_up`. Never print `SEMTWIN_KEY`.

## Run

```bash
uv run python -m sem_hunt.challenge_status
uv run python -m sem_hunt.challenge_status --json
```

Needs `uv sync --group live` and `SEMTWIN_KEY` in `.env`. The text table is the default. `--json` is the merged report for agents.

## What each endpoint owns

| Endpoint | Use it for |
| --- | --- |
| `GET /v1/leaderboard` | Our operator score and rank, team score and rank, and our run on each listed challenge (`status`, `score`). Keyed board is this competition only. |
| `GET /v1/challenges` | Every track id, including ones absent from the board: `status`, `attempts_left`, `score`, open `session`, budget. |
| `GET /v1/scores/me` | Our runs only: `tries` (restarts), `attempts` (submits on this try), `best`. |

The leaderboard lists challenges that already have runs. A `hunt-*` task with no run is `not listed` there and still appears from the challenge list. `attempts_left` is not on the leaderboard.

Report rows are this key's operator and team only. Do not paste other players' runs into chat or the ledger.

## After the query

- Relay the default text table in full (phase, attempts left, open session, score). `--json` is for agents; the table is what a human reads. Do not wait for a follow-up “summarize this.”
- Practice `try-hunt-*` and scored `hunt-*` are separate budgets.
- An open practice run is not a scored attempt. `status: available` and `attempts_left: 1` on `hunt-*` means that one-shot is unused.
- Do not append [attempt-ledger.md](../../../docs/campaigns/challenges/attempt-ledger.md) for a status read.
- Do not start a scored `hunt-*` from this skill. Phase 4 freeze: [milestones.md](../../../docs/campaigns/milestones.md).
