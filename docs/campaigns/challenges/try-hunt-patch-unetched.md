# Unetched film

| | |
| --- | --- |
| **Practice** | open (use sparingly) |
| **Scored** | **FROZEN until Phase 4** |
| Practice ID | `try-hunt-patch-unetched` |
| Scored ID (provisional) | `hunt-patch-unetched` |
| UI title | Unetched film |
| Kind | measure |

Index: [index.md](index.md).

## Task

Measure the side length of the unetched square on the metalens in metres. Look for a flat film with no pillars. Maximum relative error is $3\%$.

Shared start conditions: stage off-centre, tilted, rotated; column misaligned; image out of focus; dust and other defects; automatic corrections off.

Practice only: $1200$ simulated seconds, $420$ actions, three answers per run. Restart for a new sample. Practice always gives zero points.

## Answer

| | |
| --- | --- |
| Mode | Measure — one SI number |
| Accepted when | relative error within tolerance |
| Tolerance | $3\%$ (relative) |
| Fields | `value` [m] |

## Budget (practice)

| Limit | Value |
| --- | --- |
| Wall-clock time | $1200\,\mathrm{s}$ (server time since start, minus engine wait) |
| Actions | $420$ writes |
| Attempts | $3$ answers per run |
| Restart | yes (new sample) |
| Points | always $0$ |

Instrument clock advances only on acquire/wait. Leaving to the challenge list pauses the UI clock; the run stays open.

## Scoring (practice display)

Displayed score is $0$. Constants shown in the briefing: base $1$, $t_{\mathrm{ref}} = 900\,\mathrm{s}$, alarm penalty $0$, attempt penalty $0$.

## Locked controls

`autoBrightness`, `autoCB`, `autoContrast`, `autoFocus`, `autoLens`, `autoSource`, `autoStig`, `autoStigCentre`, `clearHistory`, `load`, `misalign`, `seed`, `specimen`, `unload`

## Exploration policy

1. Dry-run FakeSEM / sandbox first.
2. Live practice only when ready; log burns in [attempt-ledger.md](attempt-ledger.md).
3. Never `Start` the scored twin until Phase 4.

## Scored twin (FROZEN)

Same task text and tolerance. Do not open until Phase 4.

| Limit | Value |
| --- | --- |
| Wall-clock time | $600\,\mathrm{s}$ |
| Actions | $150$ (including the one answer) |
| Attempts | $1$ |
| Restart | **no** |
| Base score | $1000$ |
| $t_{\mathrm{ref}}$ | $900\,\mathrm{s}$ |
| Alarm penalty | $50$ |
| Attempt penalty | $100$ |

$$
\mathrm{score} = \mathrm{base} \cdot q \cdot e^{-t / t_{\mathrm{ref}}} \cdot e^{-\mathrm{charge} / \mathrm{dose}_{\mathrm{ref}}} - \mathrm{alarm\_penalty} \cdot \mathrm{alarms} - \mathrm{attempt\_penalty} \cdot (\mathrm{attempt} - 1)
$$

Locked controls: same as practice.

## Source

Scrape 2026-12-14 · `.local/raw_challenges.md` (gitignored).
