# Leaderboard page tour

Cleaned digest of the Bracara `/leaderboard` UI tour (8 steps). Scraped 2026-12-14 from `.local/raw_leaderboard.md` (`? Tour` on the competition leaderboard). Explains only — no key used for the scrape.

**Competition flow:** [tutorial-competition-server.md](tutorial-competition-server.md). **Rules / aggregation:** [playing-field.md](../../research/playing-field.md). **HTTP:** [twin-api.md](../../research/twin-api.md) (`GET /v1/leaderboard`, `/plays`).

## 1. Sign in with your API key

If the leaderboard is not public, paste the API key from registration, then Show leaderboard. The key stays in that browser tab and is sent only to this server. Forget my API key removes it.

**Notes**

- Team code is **not** an API key — do not paste it here.
- Staff signed in in the same browser do not need a key.
- The sign-in box shows only when the board is not public and you are not signed in.
- `/v1/info` exposes `public_leaderboard`; the 2026-12-14 signed-out UI for `sem-defect-hunt` still showed the key form — confirm live.

## 2. Competition

A server can host more than one competition. Each has its own teams and scores. The page shows title, state, and start/end when set. A closed competition still shows final scores.

Staff and public viewers get a Competition list when there is more than one. Selection is in the URL (`?competition=NAME`) so the link is shareable. A player with a key sees only that player’s competition (the API ignores a different `competition` query when keyed).

## 3. Latest plays

Newest ended runs: time, team, player, kind (`human` / `agent`), challenge, status, score. Playtest runs do not appear.

## 4. Best per player

Players ordered by score. A player’s score is the **sum of that player’s run scores**.

## 5. Teams

Teams ordered by score. For each challenge, the team uses the **best score among its players**. The team total is the sum of those per-challenge bests. Two teammates solving the same challenge count **once**.

## 6. Per challenge

Each challenge has a section with its best runs (UI tour: 20; API `challenges[id]` lists up to **50** — prefer the wire for agents). Columns: player, team, kind, status, score. Open/closed sections stay open across the 10 s refresh.

## 7. Automatic updates

While the tab is visible, the page refreshes about every **10 s**. Revoked players’ runs are omitted.

## 8. Where to read more

Tour points at organiser-side `docs/server/PARTICIPANTS.md` (scoring) and `docs/server/ADMIN.md` §4 (leaderboard page) — those paths are **not** in the public `semtwin-hackathon` GitHub tree (404 on raw fetch 2026-12-14). Participant SoT remains `/guide` and `/docs`.

## Source

| Item | Value |
| --- | --- |
| Scrape date | 2026-12-14 |
| URL | `https://virtual-sem-hackathon.bracara-photonics.com/leaderboard?competition=sem-defect-hunt` |
| Raw (gitignored) | `.local/raw_leaderboard.md` |
