# MLM3 / leaderboard — claims we will and will not make

Date: 2026-12-14. Use before writing the video script or 1–2 page summary.

SoT: [valency-literature.md](valency-literature.md) · [virtual-sem-instrument.md](virtual-sem-instrument.md) · [playing-field.md](playing-field.md).

## Will not claim

- That Bracara Virtual SEM is a **calibrated digital twin** of a named commercial instrument.
- That the imaging model is **Monte-Carlo** or quantitatively validated beyond the authors’ educational intent.
- **Novelty** for DeepFocus-class autofocus/stig, sparse/active SEM scanning, or “digital twin SEM” in general (`historic_confirm` / widely published).
- That Aguiam/Bracara **flat-optics / MEMS papers** validate the SEM simulator.
- Invented OpenAPI or scoring behavior not confirmed on the live guide / schema.
- Leaderboard results we have not earned (no premature scoring narrative).

## May claim (when evidence exists)

- We built a **closed-loop agent** on the Bracara `semtwin` API for **sem-defect-hunt**.
- Design leans follow published method priors (AF bootstrap → coarse→fine → task head → reserve submit) as **engineering choices**, not discoveries.
- **Practice** evidence: task IDs solved, action/time traces, failure modes (honest).
- **Scoring** results only after freeze + real `SUBMIT`s (accuracy / time as reported by the twin).
- Hedged line only if still true after search: *no published quantified twin method found for this specific Bracara nine-task hunt* (`literature_gap` / soft `candidate_novelty` — never “we discovered”).

## One-shot reminder

Scoring is **one answer per task per operator**. Practice until freeze. See [playing-field.md](playing-field.md).

## Checklist before upload

- [ ] No `SEMTWIN_KEY` / invite on screen or in the public repo
- [ ] Video demo is practice or clearly labeled scored run
- [ ] Summary cites keepers from [keepers.bib](keepers.bib) only where claims match tags
- [ ] Instrument described as educational / empirical twin API, not calibrated Monte-Carlo
