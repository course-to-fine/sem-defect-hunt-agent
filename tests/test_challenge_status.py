"""Offline merge of leaderboard + challenge list. No twin calls."""

from sem_hunt.challenge_status import format_status, summarize_status


def _payload():
    me = {"team": "CoarseToFine", "operator": "Brent", "kind": "human"}
    challenges = [
        {
            "id": "try-hunt-particle-find",
            "status": "open",
            "attempts_left": 3,
            "score": 0,
            "session": "sid-1",
            "budget": {"time": 1200.0, "actions": 420, "attempts": 3},
        },
        {
            "id": "hunt-particle-find",
            "status": "available",
            "attempts_left": 1,
            "score": 0,
            "session": None,
            "budget": {"time": 600.0, "actions": 150, "attempts": 1},
        },
    ]
    scores = [
        {
            "challenge": "try-hunt-particle-find",
            "status": "open",
            "attempts": 0,
            "score": 0.0,
            "tries": 3,
            "best": 0.0,
            "playtest": False,
        }
    ]
    leaderboard = {
        "competition": {
            "slug": "sem-defect-hunt",
            "title": "SEM Defect Hunt",
            "state": "open",
        },
        "operators": [
            {"team": "Other", "operator": "Ada", "kind": "human", "score": 10},
            {"team": "CoarseToFine", "operator": "Brent", "kind": "human", "score": 0},
        ],
        "teams": [
            {"team": "Other", "score": 10},
            {"team": "CoarseToFine", "score": 0},
        ],
        "challenges": {
            "try-hunt-particle-find": [
                {
                    "team": "Other",
                    "operator": "Ada",
                    "kind": "human",
                    "score": 10,
                    "status": "ended",
                },
                {
                    "team": "CoarseToFine",
                    "operator": "Brent",
                    "kind": "human",
                    "score": 0.0,
                    "status": "open",
                },
            ]
        },
    }
    return me, challenges, scores, leaderboard


def test_summarize_keeps_only_our_rows():
    me, challenges, scores, leaderboard = _payload()
    report = summarize_status(
        me=me, challenges=challenges, scores=scores, leaderboard=leaderboard
    )
    assert report["leaderboard"]["operator_rank"] == 2
    assert report["leaderboard"]["operator_score"] == 0
    assert report["leaderboard"]["team_rank"] == 2
    assert report["leaderboard"]["teams_listed"] == 2
    practice, scored = report["challenges"]
    assert practice["lane"] == "practice"
    assert practice["attempts_left"] == 3
    assert practice["session"] == "sid-1"
    assert practice["scores_me"]["tries"] == 3
    assert practice["scores_me"]["attempts"] == 0
    assert practice["leaderboard"]["our_runs"] == [
        {"status": "open", "score": 0.0, "kind": "human"}
    ]
    assert scored["lane"] == "scored"
    assert scored["attempts_left"] == 1
    assert scored["scores_me"] is None
    assert scored["leaderboard"]["listed"] is False
    assert scored["leaderboard"]["our_runs"] == []
    blob = format_status(report)
    assert "Ada" not in blob
    assert "Other" not in blob
    assert "hunt-particle-find" in blob
    assert "not listed" in blob


def test_missing_from_board_ranks_as_unlisted():
    report = summarize_status(
        me={"team": "CoarseToFine", "operator": "Brent", "kind": "human"},
        challenges=[],
        scores=[],
        leaderboard={
            "competition": {"slug": "sem-defect-hunt", "state": "open"},
            "operators": [],
            "teams": [],
            "challenges": {},
        },
    )
    text = format_status(report)
    assert "rank not listed" in text
    assert report["leaderboard"]["operator_rank"] is None
