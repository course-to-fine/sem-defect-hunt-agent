---
name: valency-campaign-research
description: >-
  Researches SEM Defect Hunt campaign claims with Valency MCP (papers, citing
  chains). Protocol is the gaia-data-science valency-handbook-research skill
  applied to microscopy / SEM / agents. Use when auditing literature for 3.2
  Defect Hunt, validating agent design against papers, or refreshing keepers.
---

# Valency campaign research

**Optional external protocol:** `gaia-data-science` skill `valency-handbook-research` (`SKILL.md` under that repo’s `.cursor/skills/`). When that file is on the machine, follow its cite-audit and result-validation steps. When it is absent, the in-repo protocol below is sufficient.

Only the claim SoT, categories, and report paths differ (below). Do not invent Bracara API behavior from papers.

This skill lives in **sem-defect-hunt-agent**. Research SoT is this repo’s `docs/`. Do not write campaign research into the robo-microscopy catalog.

## Claim source of truth

1. Extract claims from the local campaign brief ([docs/campaigns/virtual-sem.md](../../../docs/campaigns/virtual-sem.md)) plus instrument / playing-field research docs.
2. Scoring constraints (action budget, one-shot, units) are **rules** → tag `competition_constraint`, not literature claims.
3. Secondary until refreshed: prior `docs/research/*` briefs (may lag live Valency).

## Cite-audit protocol (from Gaia)

1. Confirm Valency: `list_sources` once per session (IDE MCP or CLI bridge).
2. Prefer categories `cond-mat.mtrl-sci`, `cs.CV`, `cs.LG`, `eess.IV` (and related); date floors when useful.
3. Seed from campaign thesis: closed-loop SEM agent, autofocus/stig, sparse/active scan, defect localization, digital twins, Gym sim-to-real, **and** Virtual SEM / educational SEM twin (cluster F).
4. Search: `semantic_search_papers` and/or `search_by_title` / `search_by_abstract`; expand with `find_similar_papers`, `get_citing_papers`, author tools.
5. Cap ~5–8 keepers per claim cluster. Tag each **supports**, **nuance/diverge**, or **out of scope**.
6. Write briefs under `docs/research/`.
7. Optional: `export_papers_bibtex` → [docs/research/keepers.bib](../../../docs/research/keepers.bib).

## Result-validation tags (from Gaia spine)

Assign exactly one primary tag per atomic claim:

| Tag | Meaning |
| --- | --- |
| `historic_confirm` | Matches a known microscopy / ML result |
| `consistent_nuance` | Same direction; different instrument, sample, or scale |
| `candidate_novelty` | Design-specific quantified comparison sparsely covered |
| `competition_constraint` | Driven by Bracara/MLM3 rules |
| `literature_gap` | Little comparable work; do not upgrade to novelty |

Hedge `candidate_novelty` as “not found as a quantified twin for this twin/API design,” never “we discovered.”

## Seed topics (3.2)

| Cluster | Seeds |
| --- | --- |
| A. Autofocus / stig | DeepFocus, dual-network SEM AF, RL focus / eucentric |
| B. Exploration / sparse scan | Learning-guided SEM active acquisition, adaptive partial STEM RL |
| C. Defect localization | RL SEM bbox localization, semiconductor defect AL |
| D. Agent / twin control | Coupled sample+instrument digital twins |
| E. Gym / sim-to-real | RL STEM alignment in virtual env then microscope |
| F. Virtual SEM instrument | educational SEM simulator, Aguiam, Bracara SEM twin |
| G. Acquisition SNR / denoise | SEM frame average, dwell vs multi-frame, BM3D/NLM, dose fractionation, metrology bias |
| H. SEM operator / imaging practice | low-kV / HV, WD/focus/stig, ETD vs BSE, Thermo vendor practice, defect survey `2409.06833` (CV ≠ knobs) |

## Report paths

- Spine: [docs/research/valency-literature.md](../../../docs/research/valency-literature.md)
- Operator controls: [docs/research/sem-operator-controls.md](../../../docs/research/sem-operator-controls.md)
- Decision Cards: [docs/research/decision-cards/](../../../docs/research/decision-cards/)
- Instrument: [docs/research/virtual-sem-instrument.md](../../../docs/research/virtual-sem-instrument.md)
- Playing field: [docs/research/playing-field.md](../../../docs/research/playing-field.md)
- Keepers: [docs/research/keepers.bib](../../../docs/research/keepers.bib)
- Raw dumps: [docs/research/_valency_raw/](../../../docs/research/_valency_raw/)

## Valency access

Prefer the IDE’s Valency MCP (`user-valency` / `valency`) when it is authenticated. Grok Build and Claude Code each use their own MCP login. Do not assume a Cursor-only binary path.

If IDE tools are unavailable, use the CLI token bridge from this repo:

```bash
uv run python scripts/valency_mcp_bridge.py list_sources
uv run python scripts/valency_mcp_bridge.py semantic_search_papers \
  --arg 'query=SEM frame averaging dwell time noise reduction' \
  --arg limit=8 --arg 'sources=["arxiv"]'
```

Grok Build / Cursor login from repo root (this binary path is that runtime only; Claude Code uses its own MCP auth):

```bash
AGENT=$(ls -1d ~/.config/Cursor/User/globalStorage/anysphere.cursor-agent-worker/agent-cli/.local/share/cursor-agent/versions/*/cursor-agent | sort | tail -1)
"$AGENT" mcp enable valency
"$AGENT" mcp login valency
```

Tokens stay in the runtime’s gitignored MCP auth file. Never commit them.
