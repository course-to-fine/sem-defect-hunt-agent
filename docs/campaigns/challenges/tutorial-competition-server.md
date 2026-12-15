# Play on a competition server

Cleaned digest of the Bracara UI tutorial (15 steps). Re-scraped 2026-12-14 from a **keyed** `/?remote` session (▶ Tutorial → Play on a competition server) into `.local/raw_tutorial.md`. Explains only — nothing here uses budget or an attempt. While connected, the Tutorial menu still lists **Operate the SEM**; step 7 says leave the server before running it (budget).

**Challenge briefings:** [index.md](index.md). **Rules:** [playing-field.md](../../research/playing-field.md).

## 1. Viewer of the organisers’ server

This page is a viewer of the organisers’ server. Specimens, hidden defects, and answers stay on the server. You operate the instrument with the same panel as the standalone simulator. The server judges answers and keeps the leaderboard.

## 2. Register or enter your key

Three tabs:

- **I have a key** — paste the key from registration.
- **New team** — invite code from the organisers; you create the team and become its first operator.
- **Join a team** — team code only (no invite).

Names use letters, digits, `_`, and `-`. If you already have a key, do not register again: one operator has one key.

## 3. Save the key and the team code

The key identifies you. The server shows it once and keeps only a fingerprint. The team code lets teammates join; also shown once. Copy both into a password manager. Tick “I have saved them,” then Continue.

**Notes**

- Never commit keys or team codes (`.env` / password manager only).
- The page keeps the key in memory only; after a reload, paste it again.

## 4. Pick a challenge

The track is an ordered list, the same for all players. Tutorial text says a challenge opens when the previous one finishes (solved, failed, given up, or out of budget). The 2026-12-14 scrape showed all 18 rows **Ready** — treat gating as confirm-live.

Each row shows status, score, and attempts left (or that there is no attempt limit). **Briefing** shows details. Nothing starts until you press **Start**.

## 5. Read the briefing

Read the task, budget (time, actions, attempts if limited), how the answer is judged (accepted when, tolerance), and how it is scored. Faster and more exact answers score more. Touch alarms, extra attempts, and beam dose cost points. The briefing lists locked controls. In a scored challenge these normally include automatic procedures (auto focus, auto stigmator, auto contrast/brightness, automatic alignments).

**Start** opens your run. You have one run for each challenge (practice may allow restart for a new sample — see the briefing).

## 6. The clock costs score

Instrument time passes while this page is attached to the instrument and open (~one second per second), including while you think. It counts in the score. The run ends when the budget is spent. Plan before you act.

☰ **Challenges** detaches the page and stops the clock. The run stays open; you can resume.

## 7. Operate the instrument

Controls match the standalone simulator. Drag to move the stage; wheel to zoom; W/S to focus; number fields on Navigation and Beam. Locked controls are grey; their hotkeys do nothing. In scored challenges, Auto buttons are normally locked — focus and align by hand. Each change sent to the server counts as an action.

For the full SEM operate tutorial, leave the server and use ▶ Tutorial → Operate the SEM on the standalone page (not offered while connected — those steps would spend run budget). Tracked digest: [tutorial-operate-sem.md](tutorial-operate-sem.md) (sim starts ready to image; steps 1–3 optional; contest skill ≈ navigate / focus / stig / SNR).

## 8. Challenge panel and budget

The panel shows the brief and what is left: instrument time, actions, and attempts. If there is no attempt limit, it shows attempts used. An action is a control change, a button, or a submission. Passing time is not an action.

## 9. Submit your answer

- **Locate** — submits the stage position shown in the panel.
- **Align** — type nothing; the server checks the column at that moment.
- **Measure** — type the number in SI units.

You always get a confirmation first: each submission is an action, and an attempt when the challenge limits them.

## 10. Result and attempts

A correct answer ends the run with its score. A wrong answer scores nothing and shows the server reason. If attempts are limited, a wrong answer uses one; when none remain, the run is over. With no limit, the run stays open. Extra attempts can decrease score. When a run is over, the next challenge of the track opens (confirm live if gating differs).

## 11. Give up

You can abandon a challenge (score zero; confirm first). If the server allows it, you can restart later. The next challenge opens.

## 12. Practice in the sandbox

The sandbox is an instrument with no score. Choose specimen and seed. Use it to learn controls before the clock matters. It closes after a period of no use. Sandbox is **not** a challenge run.

## 13. Leaderboard

Best scores for your competition appear here and on the full leaderboard page (menu / panel link). If the board is not public, that page asks for your API key again (team code is not accepted there). Aggregation rules and the dedicated page tour: [tutorial-leaderboard.md](tutorial-leaderboard.md).

## 14. Feedback

After you solve or finish a challenge, rate it (1–5), note difficulty, and comment. Helps organisers improve challenges. Available in the result and next to finished challenges in the list.

## 15. Done

Flow: register or enter a key → read the briefing → play → submit → read the result.

## Source

| Item | Value |
| --- | --- |
| Scrape date | 2026-12-14 |
| Raw (gitignored) | `.local/raw_tutorial.md` |
| Related | [tutorial-leaderboard.md](tutorial-leaderboard.md) |
