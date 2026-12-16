"""Read-only status for every challenge on this operator's key.

Merges ``GET /v1/challenges`` (attempts left, session), ``GET /v1/scores/me``
(tries and attempts on our runs), and ``GET /v1/leaderboard`` (our board row).
Never starts, restarts, submits, or gives up.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Mapping, Sequence


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-challenge-status",
        description=(
            "Print this operator's status on every challenge "
            "(leaderboard + attempts left). Does not start a run."
        ),
    )
    p.add_argument(
        "--json",
        action="store_true",
        help="Print the merged report as JSON.",
    )
    return p


def summarize_status(
    *,
    me: Mapping[str, Any],
    challenges: Sequence[Mapping[str, Any]],
    scores: Sequence[Mapping[str, Any]],
    leaderboard: Mapping[str, Any],
) -> dict[str, Any]:
    """Build a report that contains only this operator's rows."""
    team = str(me.get("team") or "")
    operator = str(me.get("operator") or "")
    scores_by_id = {
        str(row.get("challenge")): dict(row)
        for row in scores
        if row.get("challenge")
    }
    board_challenges = leaderboard.get("challenges") or {}
    operators = list(leaderboard.get("operators") or [])
    teams = list(leaderboard.get("teams") or [])
    op_rank = _rank(
        operators, lambda row: row.get("team") == team and row.get("operator") == operator
    )
    team_rank = _rank(teams, lambda row: row.get("team") == team)
    op_row = operators[op_rank - 1] if op_rank else None
    team_row = teams[team_rank - 1] if team_rank else None

    rows: list[dict[str, Any]] = []
    for chal in challenges:
        cid = str(chal.get("id") or "")
        if not cid:
            continue
        mine = _our_board_runs(board_challenges.get(cid), team=team, operator=operator)
        score_row = scores_by_id.get(cid)
        budget = chal.get("budget") if isinstance(chal.get("budget"), Mapping) else {}
        rows.append(
            {
                "id": cid,
                "lane": _lane(cid),
                "status": chal.get("status"),
                "attempts_left": chal.get("attempts_left"),
                "score": chal.get("score"),
                "session": chal.get("session"),
                "budget": {
                    "time_s": budget.get("time"),
                    "actions": budget.get("actions"),
                    "attempts": budget.get("attempts"),
                },
                "scores_me": _scores_me(score_row),
                "leaderboard": {
                    "listed": cid in board_challenges,
                    "our_runs": mine,
                },
            }
        )

    competition = leaderboard.get("competition")
    if not isinstance(competition, Mapping):
        competition = {}
    return {
        "operator": {
            "team": team,
            "operator": operator,
            "kind": me.get("kind"),
        },
        "competition": {
            "slug": competition.get("slug"),
            "title": competition.get("title"),
            "state": competition.get("state"),
        },
        "leaderboard": {
            "operator_score": None if op_row is None else op_row.get("score"),
            "operator_rank": op_rank,
            "operators_listed": len(operators),
            "team_score": None if team_row is None else team_row.get("score"),
            "team_rank": team_rank,
            "teams_listed": len(teams),
        },
        "challenges": rows,
    }


def format_status(report: Mapping[str, Any]) -> str:
    """Plain-text table of the merged report."""
    op = report["operator"]
    comp = report["competition"]
    board = report["leaderboard"]
    lines = [
        f"{op['team']} / {op['operator']} ({op.get('kind') or 'unknown'})",
        f"competition {comp.get('slug')} ({comp.get('state')})",
        "leaderboard operator score "
        f"{_dash(board.get('operator_score'))} "
        f"rank {_rank_text(board.get('operator_rank'), board.get('operators_listed'))}",
        "leaderboard team score "
        f"{_dash(board.get('team_score'))} "
        f"rank {_rank_text(board.get('team_rank'), board.get('teams_listed'))}",
        "",
        f"{'id':<28} {'lane':<9} {'status':<10} {'left':>4} {'score':>8} {'tries':>5}  board",
    ]
    for row in report["challenges"]:
        me_row = row.get("scores_me") or {}
        lines.append(
            f"{row['id']:<28} {row['lane']:<9} {str(row.get('status') or '—'):<10} "
            f"{_dash(row.get('attempts_left')):>4} {_dash(row.get('score')):>8} "
            f"{_dash(me_row.get('tries')):>5}  {_board_cell(row)}"
        )
    return "\n".join(lines)


def fetch_status(client: Any) -> dict[str, Any]:
    """Read leaderboard, challenge list, and scores. Does not open a session."""
    return summarize_status(
        me=client.me(),
        challenges=client.challenges(),
        scores=client.scores(),
        leaderboard=client.leaderboard(),
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    from sem_hunt.backends.twin import load_dotenv, make_client

    load_dotenv()
    try:
        client = make_client()
    except (ImportError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    try:
        report = fetch_status(client)
    except Exception as exc:  # noqa: BLE001
        print(f"status query failed: {exc}", file=sys.stderr)
        return 1
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()
    if args.json:
        print(json.dumps(report, indent=2, default=str))
    else:
        print(format_status(report))
    return 0


def _lane(challenge_id: str) -> str:
    if challenge_id.startswith("try-"):
        return "practice"
    if challenge_id.startswith("hunt-"):
        return "scored"
    return "other"


def _rank(rows: Sequence[Mapping[str, Any]], pred: Any) -> int | None:
    for index, row in enumerate(rows, start=1):
        if pred(row):
            return index
    return None


def _our_board_runs(
    runs: Any, *, team: str, operator: str
) -> list[dict[str, Any]]:
    if not isinstance(runs, list):
        return []
    out: list[dict[str, Any]] = []
    for run in runs:
        if not isinstance(run, Mapping):
            continue
        if run.get("team") != team or run.get("operator") != operator:
            continue
        out.append(
            {
                "status": run.get("status"),
                "score": run.get("score"),
                "kind": run.get("kind"),
            }
        )
    return out


def _scores_me(row: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "status": row.get("status"),
        "attempts": row.get("attempts"),
        "tries": row.get("tries"),
        "score": row.get("score"),
        "best": row.get("best"),
        "playtest": row.get("playtest"),
    }


def _board_cell(row: Mapping[str, Any]) -> str:
    info = row.get("leaderboard") or {}
    runs = info.get("our_runs") or []
    if not info.get("listed"):
        return "not listed"
    if not runs:
        return "listed, no our run"
    parts = [f"{run.get('status')} {_dash(run.get('score'))}" for run in runs]
    return "; ".join(parts)


def _dash(value: Any) -> str:
    if value is None or value == "":
        return "—"
    return str(value)


def _rank_text(rank: Any, listed: Any) -> str:
    if rank is None:
        return "not listed"
    return f"{rank}/{listed}"


if __name__ == "__main__":
    raise SystemExit(main())
