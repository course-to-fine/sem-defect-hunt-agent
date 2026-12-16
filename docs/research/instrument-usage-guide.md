# Instrument usage guide — Virtual SEM / semtwin

Date: 2026-12-14. Operator-facing record for this repo: how to run the twin, and a **clear map of coordinate systems**.

**Official sources (authoritative for twin behaviour)**

| Source | URL / path | Owns |
| --- | --- | --- |
| Participant guide | [https://virtual-sem-hackathon.bracara-photonics.com/guide](https://virtual-sem-hackathon.bracara-photonics.com/guide) | Getting started, controls, image/stage geometry, client, challenges |
| API reference | [https://virtual-sem-hackathon.bracara-photonics.com/docs](https://virtual-sem-hackathon.bracara-photonics.com/docs) | HTTP/WS contract |
| OpenAPI | [`/v1/openapi.json`](https://virtual-sem-hackathon.bracara-photonics.com/v1/openapi.json) | Payload shapes |
| Local scrape | `.local/raw_guide.md` (gitignored) | Raw guide text used for this digest |

**This repo’s digests**

| Doc | Role |
| --- | --- |
| This file | Usage + **coordinate systems** SoT |
| [twin-api.md](twin-api.md) | HTTP/WS digest (includes a short geometry section) |
| [sem-operator-controls.md](sem-operator-controls.md) | Knob intent → twin keys |
| [tutorial-operate-sem.md](../campaigns/challenges/tutorial-operate-sem.md) | Browser SOP (steps 0–9) |
| [virtual-sem-instrument.md](virtual-sem-instrument.md) | Is / is-not |

**Notes**

- Do not invent OpenAPI or scoring behaviour. Confirm knobs on live `schema` / challenge `locked`.
- Units are SI (m, s, V, …). Stage travel is ±$0.6\,\mathrm{mm}$ unless schema says otherwise.

---

## 1 · Sessions (sandbox vs challenge)

| Mode | How | Score | Typical use |
| --- | --- | --- | --- |
| Sandbox | `POST /v1/sessions` / `SemTwinSession.open_sandbox` | none | Survey, geometry checks, demo |
| Practice challenge | `…/challenges/try-hunt-*/start` | 0 pts | Learn tasks without burning scored one-shots |
| Scored challenge | `…/challenges/hunt-*/start` | leaderboard | **One run per operator per task** |

Contest budgets and task table: [playing-field.md](playing-field.md). Phase gates: [milestones.md](../campaigns/milestones.md).

---

## 2 · Coordinate systems

Three frames matter: **image pixels**, **stage metres**, and **field of view (HFW)**. They are linked by twin geometry below (official guide + `/docs`, twin v1.15.x).

### 2.1 Image pixels $(u, v)$

| Quantity | Convention |
| --- | --- |
| Frame | Default **1024 × 768**, 16-bit grayscale PNG (`0`…`65535`) |
| Origin | $(u, v) = (0, 0)$ at **top-left** |
| Axes | $u$ = column (rightward); $v$ = row (downward) |
| Centre | $(u_c, v_c) = (512, 384)$ at default resolution |
| Scan | Line by line; after a control change, only rows scanned afterward show new settings — wait one full frame (`acquire` / `wait(frameTime + 0.05)`) |

Lower `res` / TV scan change pixel count; centre and formulas scale with the active frame size when not at 1024×768.

### 2.2 Field of view and pixel size

$$
\mathrm{hfw} = \frac{0.127\,\mathrm{m}}{\mathrm{mag}},\qquad
\mathrm{pixel} = \frac{\mathrm{hfw}}{W}
$$

with $W = 1024$ at default width. Readouts expose `hfw` and `pixel` in metres. Vertical FOV height is $\mathrm{hfw}\cdot H/W$ (e.g. $768/1024$ of HFW).

### 2.3 Stage $(x, y)$ — specimen under the beam

| Quantity | Convention |
| --- | --- |
| Controls | `stageX`, `stageY` in metres |
| Range | typically ±$0.6\,\mathrm{mm}$ (confirm schema) |
| Motion meaning | Stage moves the **specimen**. Increase `stageX` → image content moves **right**; increase `stageY` → content moves **down** |

**Implication for features in the frame:** a feature that appears to the **left** of centre sits at a **higher** `stageX` than the beam centre (because moving stage $+X$ shifts content right, which is how you bring a left-side feature to centre). Same for $Y$ / up.

### 2.4 Centre a feature at pixel $(u, v)$

With scan rotation `srot = 0` and no tilt (official guide):

$$
\Delta\mathrm{stageX} = -(u - u_c)\cdot\mathrm{pixel},\qquad
\Delta\mathrm{stageY} = -(v - v_c)\cdot\mathrm{pixel}
$$

At default resolution $u_c=512$, $v_c=384$. Equivalent inverse (feature stage from pixel, given current stage centre $(x_0,y_0)$):

$$
x = x_0 - (u - u_c)\cdot\mathrm{pixel},\qquad
y = y_0 - (v - v_c)\cdot\mathrm{pixel}
$$

So image **left** ($u=0$) maps to stage $x_0 + u_c\cdot\mathrm{pixel}$ (higher $x$), and image **top** ($v=0$) to higher $y$.

### 2.5 Quick orientation card

| Image side | Pixel | Relative to stage centre |
| --- | --- | --- |
| Left | small $u$ | $+\,\mathrm{stageX}$ |
| Right | large $u$ | $-\,\mathrm{stageX}$ |
| Top | small $v$ | $+\,\mathrm{stageY}$ |
| Bottom | large $v$ | $-\,\mathrm{stageY}$ |

| You command | Content on screen |
| --- | --- |
| `stageX` ↑ | shifts **right** |
| `stageY` ↑ | shifts **down** |

### 2.6 Other pose knobs

| Knob | Role |
| --- | --- |
| `wd` | Working distance [m] (Z-like) |
| `tilt`, `rot` / `srot` | Specimen / scan rotation [rad] — **centring formulas above assume 0** |
| `mag` | Sets HFW (and thus `pixel`) |

Locate answers submit stage $(x,y)$ that **centres** the target; at submit the target must be in FOV, sharp, and ≥15 px across ([playing-field.md](playing-field.md)).

---

## 3 · Survey / review conventions (this repo)

Sandbox survey tiles store `stage_x`, `stage_y`, `mag`, `hfw`, `pixel`, and image shape. Review and overview stitching use the same twin map as §2.4.

| Artifact | Geometry |
| --- | --- |
| Tile PNG | SEM image: left/top = $+\,\mathrm{stageX}/Y$ relative to tile centre |
| Overview stitch (`mode: stage_stitch`) | Continuous stage-space composite; image left/top = high stage $x$/$y$ |
| Mosaic viewer | Places FOVs in stage space with the same flip; zoom out shows neighbours |
| Contaminant detect | Blob centroids use the same pixel→stage map; see [sandbox-survey.md](../campaigns/sandbox-survey.md) |

Rebuild overview after a hi-res mosaic:

```bash
uv run python -m sem_hunt.survey_review traces/survey-mems-mosaic --rebuild-overview
```

Sandbox survey notes: [sandbox-survey.md](../campaigns/sandbox-survey.md).

---

## 4 · Minimal operator loop (API)

1. `GET /v1/info` — twin version, limits, docs map.
2. Open **sandbox** (or a practice challenge when Phase 2 allows).
3. `schema` → writable controls / actions.
4. Set beam (`hv`, `detector`, `mag`, …) → `acquire` full frame.
5. Navigate with §2.4; refine focus/SNR ([DC-002](decision-cards/DC-002-instrument-snr-controls.md), [DC-003](decision-cards/DC-003-hv-detector-wd.md)).
6. Always `close()` the session.

UI SOP for the browser panel: [tutorial-operate-sem.md](../campaigns/challenges/tutorial-operate-sem.md).

---

## 5 · Evidence log

| Claim | Source |
| --- | --- |
| Image 1024×768, row 0 top; stage $+X$ → content right; centre formula | Official `/guide` (scraped `.local/raw_guide.md`); [twin-api.md](twin-api.md) § Image and stage geometry |
| `hfw = 0.127/\mathrm{mag}`, `pixel = \mathrm{hfw}/1024` | Same |
| Stage ±0.6 mm | Live schema / twin-api digest |
| Survey stitch / review flip | This repo’s `survey_map.build_overview_stage_stitch`, `survey_review` (matches §2.4) |
