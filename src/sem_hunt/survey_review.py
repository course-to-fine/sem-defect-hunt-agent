"""Build a self-contained review.html for a sandbox survey run directory."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def build_review_html(run_dir: Path | str) -> Path:
    """Write ``review.html`` beside ``map.json`` in ``run_dir``."""
    run_dir = Path(run_dir)
    map_path = run_dir / "map.json"
    if not map_path.is_file():
        raise FileNotFoundError(f"missing map.json in {run_dir}")
    data = json.loads(map_path.read_text(encoding="utf-8"))
    tiles = data.get("tiles") or []
    phase_rank = {
        "hires": 0,
        "ladder": 1,
        "candidate": 2,
        "pitch": 3,
        "overview": 4,
    }
    tiles_sorted = sorted(
        tiles,
        key=lambda t: (
            phase_rank.get(str(t.get("phase")), 9),
            -float(t.get("mag") or 0),
            -float(t.get("score") or 0),
            int(t.get("index") or 0),
        ),
    )
    payload = {
        "specimen": data.get("specimen"),
        "seed": data.get("seed"),
        "borders": data.get("borders"),
        "lattice": data.get("lattice"),
        "tiles": tiles,
        "tiles_sorted": tiles_sorted,
        "candidates": data.get("candidates") or [],
        "notes": data.get("notes") or [],
        "overview_meta": data.get("overview_meta"),
        "overview_png": "overview.png"
        if (run_dir / "overview.png").is_file()
        else None,
        "run_name": run_dir.name,
    }
    html = _HTML_TEMPLATE.replace("__SURVEY_DATA__", json.dumps(payload))
    out = run_dir / "review.html"
    out.write_text(html, encoding="utf-8")
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-survey-review",
        description="Regenerate review.html for an existing survey run directory.",
    )
    p.add_argument(
        "run_dir",
        type=Path,
        help="Survey artifact directory containing map.json (and tiles/).",
    )
    p.add_argument(
        "--rebuild-overview",
        action="store_true",
        help="Rebuild overview.png from hires (else overview) tiles with SEM stage flip.",
    )
    p.add_argument(
        "--overview-phase",
        default="hires",
        help="Tile phase for --rebuild-overview (default hires; use overview to force).",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.rebuild_overview:
            from sem_hunt.survey_map import rebuild_overview_from_run

            rebuild_overview_from_run(
                args.run_dir, phase=args.overview_phase or None, thumb=96
            )
        path = build_review_html(args.run_dir)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps({"ok": True, "review": str(path)}))
    return 0


# Click overview → zoom centered on stage; pan; mark sphere center+radius.
_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Survey review</title>
<style>
  :root {
    --bg: #0e1014; --panel: #171a21; --text: #eceff3; --muted: #8b939e;
    --accent: #6aa8ff; --mark: #ff6b6b; --line: #2a303c; --sphere: #5dffa8;
  }
  * { box-sizing: border-box; }
  html, body { height: 100%; margin: 0; background: var(--bg); color: var(--text);
    font-family: ui-sans-serif, system-ui, sans-serif; }
  .app { height: 100%; display: grid; grid-template-rows: auto 1fr auto; }
  header {
    display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap;
    padding: 0.45rem 0.75rem; border-bottom: 1px solid var(--line); background: var(--panel);
  }
  header h1 { font-size: 0.95rem; margin: 0; font-weight: 600; }
  header .meta { color: var(--muted); font-size: 0.78rem; }
  header .grow { flex: 1; }
  button, select {
    background: #222833; color: var(--text); border: 1px solid var(--line);
    border-radius: 6px; padding: 0.35rem 0.55rem; cursor: pointer; font: inherit;
  }
  button.primary { background: var(--accent); color: #0b1020; border: none; font-weight: 600; }
  button.active { border-color: var(--sphere); color: var(--sphere); }
  button:disabled { opacity: 0.4; cursor: default; }
  .stage {
    display: grid; grid-template-columns: minmax(170px, 230px) 1fr minmax(210px, 270px);
    min-height: 0;
  }
  @media (max-width: 900px) {
    .stage { grid-template-columns: 1fr; }
  }
  .side, .ann {
    border-right: 1px solid var(--line); padding: 0.55rem; overflow: auto; background: var(--panel);
  }
  .ann { border-right: none; border-left: 1px solid var(--line); }
  .viewer {
    min-height: 0; position: relative; overflow: hidden; background: #000;
    cursor: grab;
  }
  .viewer.sphere-mode { cursor: crosshair; }
  .viewer.panning { cursor: grabbing; }
  #panLayer {
    position: absolute; left: 0; top: 0; transform-origin: 0 0; will-change: transform;
  }
  #mosaic {
    position: relative; left: 0; top: 0; background: #050607;
  }
  #mosaic img.tile {
    position: absolute; display: block; image-rendering: pixelated;
    user-select: none; max-width: none; max-height: none;
    border: 0; padding: 0; margin: 0;
  }
  #overlay {
    position: absolute; left: 0; top: 0; pointer-events: none; overflow: visible;
  }
  .viewer .hud {
    position: absolute; left: 0.5rem; top: 0.5rem; z-index: 2;
    background: rgba(14,16,20,0.75); border: 1px solid var(--line); border-radius: 6px;
    padding: 0.35rem 0.5rem; font-size: 0.75rem; font-family: ui-monospace, monospace;
    color: var(--muted); pointer-events: none;
  }
  .viewer .nav {
    position: absolute; right: 0.5rem; bottom: 0.5rem; z-index: 2;
    display: flex; gap: 0.35rem;
  }
  #overviewMini {
    width: 100%; background: #000; border: 1px solid var(--line); border-radius: 4px;
    cursor: crosshair; image-rendering: pixelated; display: block;
  }
  .cap {
    font-size: 0.72rem; color: var(--muted); margin-top: 0.35rem;
    font-family: ui-monospace, monospace; word-break: break-all; white-space: pre-wrap;
  }
  h2 { font-size: 0.68rem; text-transform: uppercase; letter-spacing: 0.05em;
       color: var(--muted); margin: 0.55rem 0 0.3rem; }
  #candList, #annList { list-style: none; padding: 0; margin: 0; }
  #candList li, #annList li {
    padding: 0.35rem 0.4rem; border: 1px solid var(--line); border-radius: 4px;
    margin-bottom: 0.28rem; cursor: pointer; font-size: 0.76rem;
  }
  #candList li.active, #candList li:hover, #annList li:hover { border-color: var(--accent); }
  .film {
    border-top: 1px solid var(--line); background: var(--panel);
    padding: 0.4rem 0.55rem; overflow-x: auto; white-space: nowrap;
  }
  .film img {
    height: 68px; width: auto; margin-right: 0.3rem; border: 2px solid transparent;
    border-radius: 3px; cursor: pointer; image-rendering: pixelated; vertical-align: middle;
    background: #000;
  }
  .film img.active { border-color: var(--accent); }
  label { display: block; font-size: 0.72rem; color: var(--muted); margin-top: 0.4rem; }
  textarea, select { width: 100%; margin-top: 0.15rem; background: #222833; color: var(--text);
    border: 1px solid var(--line); border-radius: 6px; padding: 0.35rem; font: inherit; }
  textarea { min-height: 3.2rem; resize: vertical; }
  .row { display: flex; gap: 0.35rem; flex-wrap: wrap; margin-top: 0.45rem; }
  kbd { border: 1px solid var(--line); border-radius: 3px; padding: 0 0.22rem; font-size: 0.7rem; }
  .hint { font-size: 0.72rem; color: var(--muted); margin-top: 0.35rem; line-height: 1.35; }
</style>
</head>
<body>
<div class="app">
  <header>
    <h1>Survey review</h1>
    <span class="meta" id="hdrMeta"></span>
    <span class="grow"></span>
    <span class="meta">mosaic pan/zoom · click overview · <kbd>s</kbd> sphere</span>
    <button type="button" id="btnSphere">Mark sphere</button>
    <button type="button" id="btnPrev">Prev</button>
    <button type="button" id="btnNext">Next</button>
  </header>
  <div class="stage">
    <aside class="side">
      <h2>Overview</h2>
      <img id="overviewMini" alt="overview"/>
      <div class="cap" id="stageCap">Click overview to zoom there</div>
      <h2>Candidates</h2>
      <ul id="candList"></ul>
      <h2>Filter</h2>
      <select id="phaseFilter">
        <option value="all">all phases</option>
        <option value="hires">hires</option>
        <option value="ladder">ladder</option>
        <option value="candidate">candidate</option>
        <option value="overview">overview</option>
        <option value="pitch">pitch</option>
      </select>
    </aside>
    <main class="viewer" id="viewer">
      <div class="hud" id="hud">—</div>
      <div id="panLayer">
        <div id="mosaic"></div>
        <svg id="overlay" xmlns="http://www.w3.org/2000/svg"></svg>
      </div>
      <div class="nav">
        <button type="button" id="btnFit">Fit mosaic</button>
        <button type="button" id="btnRecenter">Recenter</button>
      </div>
    </main>
    <aside class="ann">
      <h2>This tile</h2>
      <div class="cap" id="tileCap"></div>
      <h2>Sphere annotate</h2>
      <div class="hint">Enable <b>Mark sphere</b>, click bead centre, drag to the rim, release. Saves centre + radius in metres.</div>
      <div class="cap" id="sphereCap">No draft</div>
      <label>Label
        <select id="annLabel">
          <option value="bead">bead / contaminant</option>
          <option value="defect">defect</option>
          <option value="feature">feature</option>
          <option value="ignore">ignore</option>
        </select>
      </label>
      <label>Note<textarea id="annNote" placeholder="Optional"></textarea></label>
      <div class="row">
        <button type="button" class="primary" id="btnSaveSphere" disabled>Save sphere</button>
        <button type="button" id="btnClearDraft">Clear draft</button>
      </div>
      <div class="row">
        <button type="button" id="btnExport">Export JSON</button>
        <button type="button" id="btnImport">Import</button>
      </div>
      <input type="file" id="importFile" accept="application/json,.json" hidden/>
      <h2>Saved</h2>
      <ul id="annList"></ul>
    </aside>
  </div>
  <div class="film" id="film"></div>
</div>
<script>
const DATA = __SURVEY_DATA__;
const storageKey = "sem-hunt-survey-ann:" + (DATA.run_name || "run");
const CLICK_ZOOM = 8;          // relative to fit-mosaic scale
const M_TO_PX = 5e5;           // 1 µm → 0.5 CSS px at scale=1

let view = { index: 0, scale: 1, x: 0, y: 0, focusStage: null };
let world = { originX: 0, originY: 0, widthPx: 1, heightPx: 1 };
let annotations = loadAnnotations();
let sphereMode = false;
let draft = null; // {lx,ly,r_layer, stage_x, stage_y, radius_m}
let draggingPan = false, dragLast = null;
let drawingSphere = false;
let mosaicBuiltFor = "";

function loadAnnotations() {
  try {
    const raw = localStorage.getItem(storageKey);
    return raw ? (JSON.parse(raw) || []) : [];
  } catch (e) { return []; }
}
function persist() {
  localStorage.setItem(storageKey, JSON.stringify(annotations));
  renderAnnList();
}
function mosaicTiles() {
  const phase = document.getElementById("phaseFilter").value;
  const src = DATA.tiles_sorted || DATA.tiles || [];
  if (phase !== "all") return src.filter(t => t.phase === phase);
  // Prefer continuous hi-res coverage when present.
  const hires = src.filter(t => t.phase === "hires");
  return hires.length ? hires : src;
}
function filteredTiles() { return mosaicTiles(); }
function currentTile() {
  const list = filteredTiles();
  if (!list.length) return null;
  view.index = Math.max(0, Math.min(list.length - 1, view.index));
  return list[view.index];
}
function tileHalf(t) {
  const w = (t.shape && t.shape[1]) || 1024;
  const h = (t.shape && t.shape[0]) || 768;
  const pixel = t.pixel || ((t.hfw || 1e-4) / w);
  const hfw = t.hfw || pixel * w;
  return { halfX: hfw / 2, halfY: (hfw * h / w) / 2, pixel, w, h, hfw };
}
function tileCovers(t, x, y) {
  const { halfX, halfY } = tileHalf(t);
  return Math.abs(x - t.stage_x) <= halfX * 1.02 && Math.abs(y - t.stage_y) <= halfY * 1.02;
}
function nearestTile(x, y) {
  let best = null, bestD = Infinity;
  for (const t of mosaicTiles()) {
    const d = (t.stage_x - x) ** 2 + (t.stage_y - y) ** 2;
    if (d < bestD) { bestD = d; best = t; }
  }
  return best;
}
function bestTileForStage(x, y) {
  const covering = mosaicTiles().filter(t => tileCovers(t, x, y));
  const pool = covering.length ? covering : [nearestTile(x, y)].filter(Boolean);
  pool.sort((a, b) => (b.mag || 0) - (a.mag || 0));
  return pool[0] || null;
}
/** Twin digest: image left/top = stage centre ± half (X/Y flipped into image). */
function stageToLayer(sx, sy) {
  return {
    x: (world.originX - sx) * M_TO_PX,
    y: (world.originY - sy) * M_TO_PX,
  };
}
function layerToStage(lx, ly) {
  return {
    x: world.originX - lx / M_TO_PX,
    y: world.originY - ly / M_TO_PX,
  };
}
function clientToLayer(ev) {
  const viewer = document.getElementById("viewer");
  const rect = viewer.getBoundingClientRect();
  const vx = ev.clientX - rect.left;
  const vy = ev.clientY - rect.top;
  return {
    x: (vx - view.x) / view.scale,
    y: (vy - view.y) / view.scale,
  };
}
function clientToStage(ev) {
  const L = clientToLayer(ev);
  return layerToStage(L.x, L.y);
}
function overviewClickToStage(ev) {
  const img = document.getElementById("overviewMini");
  const meta = DATA.overview_meta;
  const rect = img.getBoundingClientRect();
  const px = (ev.clientX - rect.left) * (img.naturalWidth / Math.max(rect.width, 1));
  const py = (ev.clientY - rect.top) * (img.naturalHeight / Math.max(rect.height, 1));
  // Continuous stage-space stitch (matches mosaic viewer geometry).
  if (meta && meta.mode === "stage_stitch" && img.naturalWidth) {
    const w = meta.width || img.naturalWidth;
    const h = meta.height || img.naturalHeight;
    const fx = px / Math.max(w, 1);
    const fy = py / Math.max(h, 1);
    // Image left/top = +stage (x_max / y_max).
    return {
      x: meta.x_max - fx * (meta.x_max - meta.x_min),
      y: meta.y_max - fy * (meta.y_max - meta.y_min),
    };
  }
  if (!meta || !meta.thumb || !img.naturalWidth) {
    const fx = (ev.clientX - rect.left) / Math.max(rect.width, 1);
    const fy = (ev.clientY - rect.top) / Math.max(rect.height, 1);
    const b = DATA.borders;
    if (!b) return null;
    // SEM flip: left of overview → +stage X when borders used as fallback.
    return {
      x: b.x_max - fx * (b.x_max - b.x_min),
      y: b.y_max - fy * (b.y_max - b.y_min),
    };
  }
  const col = Math.min(meta.cols - 1, Math.max(0, Math.floor(px / meta.thumb)));
  const row = Math.min(meta.rows - 1, Math.max(0, Math.floor(py / meta.thumb)));
  const cell = (meta.cells || []).find(c => c.row === row && c.col === col);
  const sx = cell ? cell.stage_x : (meta.xs || [])[col];
  const sy = cell ? cell.stage_y : (meta.ys || [])[row];
  const fx = (px - col * meta.thumb) / meta.thumb;
  const fy = (py - row * meta.thumb) / meta.thumb;
  const t0 = (DATA.tiles || []).find(t => t.index === (cell && cell.tile_index));
  const geom = t0 ? tileHalf(t0) : { halfX: 1e-4, halfY: 7.5e-5 };
  // Twin SEM: image left/top = +stage X/Y (opposite of naive fx→+x).
  return {
    x: sx - (fx - 0.5) * 2 * geom.halfX,
    y: sy - (fy - 0.5) * 2 * geom.halfY,
  };
}
function computeWorld(tiles) {
  let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
  for (const t of tiles) {
    const { halfX, halfY } = tileHalf(t);
    xMin = Math.min(xMin, t.stage_x - halfX);
    xMax = Math.max(xMax, t.stage_x + halfX);
    yMin = Math.min(yMin, t.stage_y - halfY);
    yMax = Math.max(yMax, t.stage_y + halfY);
  }
  if (!Number.isFinite(xMin)) {
    const b = DATA.borders || { x_min: -6e-4, x_max: 6e-4, y_min: -6e-4, y_max: 6e-4 };
    xMin = b.x_min; xMax = b.x_max; yMin = b.y_min; yMax = b.y_max;
  }
  // Pad slightly; origin = max stage corner so +stage maps left/up like SEM images.
  const pad = 0.02 * Math.max(xMax - xMin, yMax - yMin, 1e-6);
  world.originX = xMax + pad;
  world.originY = yMax + pad;
  world.widthPx = Math.max(1, (xMax - xMin + 2 * pad) * M_TO_PX);
  world.heightPx = Math.max(1, (yMax - yMin + 2 * pad) * M_TO_PX);
}
function buildMosaic() {
  const tiles = mosaicTiles();
  const key = document.getElementById("phaseFilter").value + ":" + tiles.map(t => t.path).join("|");
  if (key === mosaicBuiltFor) return;
  mosaicBuiltFor = key;
  computeWorld(tiles);
  const mosaic = document.getElementById("mosaic");
  mosaic.style.width = world.widthPx + "px";
  mosaic.style.height = world.heightPx + "px";
  mosaic.innerHTML = "";
  // Lower mag first so higher mag paints on top in overlaps.
  const ordered = tiles.slice().sort((a, b) => (a.mag || 0) - (b.mag || 0));
  for (const t of ordered) {
    const { halfX, halfY, hfw } = tileHalf(t);
    const leftTop = stageToLayer(t.stage_x + halfX, t.stage_y + halfY);
    const im = document.createElement("img");
    im.className = "tile";
    im.draggable = false;
    im.src = t.path;
    im.alt = `#${t.index}`;
    im.title = `#${t.index} ${t.phase} mag=${t.mag}`;
    im.style.left = leftTop.x + "px";
    im.style.top = leftTop.y + "px";
    im.style.width = (hfw * M_TO_PX) + "px";
    im.style.height = (2 * halfY * M_TO_PX) + "px";
    im.style.zIndex = String(Math.round(t.mag || 1));
    im.onclick = (ev) => {
      if (sphereMode) return;
      const st = clientToStage(ev);
      openStage(st.x, st.y, 1);
    };
    mosaic.appendChild(im);
  }
  sizeOverlay();
}
function applyTransform() {
  const layer = document.getElementById("panLayer");
  layer.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
  drawOverlay();
  updateHud();
}
function fitScale() {
  const viewer = document.getElementById("viewer");
  return Math.min(
    viewer.clientWidth / world.widthPx,
    viewer.clientHeight / world.heightPx
  );
}
function fit() {
  buildMosaic();
  const viewer = document.getElementById("viewer");
  const s = fitScale();
  view.scale = s;
  view.x = (viewer.clientWidth - world.widthPx * s) / 2;
  view.y = (viewer.clientHeight - world.heightPx * s) / 2;
  view.focusStage = null;
  applyTransform();
}
function centerOnStage(x, y, zoomMul) {
  buildMosaic();
  const viewer = document.getElementById("viewer");
  const L = stageToLayer(x, y);
  const fitS = fitScale();
  view.scale = fitS * (zoomMul || CLICK_ZOOM);
  view.x = viewer.clientWidth / 2 - L.x * view.scale;
  view.y = viewer.clientHeight / 2 - L.y * view.scale;
  view.focusStage = { x, y };
  selectTileAt(x, y);
  applyTransform();
}
function selectTileAt(x, y) {
  const t = bestTileForStage(x, y);
  if (!t) return;
  const list = filteredTiles();
  const i = list.findIndex(tile => tile.path === t.path);
  if (i >= 0) view.index = i;
  showTileMeta();
  renderFilm();
}
function openStage(x, y, zoomMul) {
  // Keep current phase filter (hires mosaic) so zoom-out still shows neighbors.
  if (document.getElementById("phaseFilter").value === "all" &&
      (DATA.tiles || []).some(t => t.phase === "hires")) {
    document.getElementById("phaseFilter").value = "hires";
    mosaicBuiltFor = "";
  }
  buildMosaic();
  centerOnStage(x, y, zoomMul == null ? CLICK_ZOOM : zoomMul);
  renderCandList();
  document.getElementById("stageCap").textContent =
    `click → X=${x.toExponential(4)}  Y=${y.toExponential(4)}`;
}
function viewCenterStage() {
  const viewer = document.getElementById("viewer");
  const rect = viewer.getBoundingClientRect();
  return clientToStage({
    clientX: rect.left + viewer.clientWidth / 2,
    clientY: rect.top + viewer.clientHeight / 2,
  });
}
function updateHud() {
  const t = currentTile();
  const hud = document.getElementById("hud");
  const focus = view.focusStage || viewCenterStage();
  const line1 = t ? `#${t.index} ${t.phase} mag=${t.mag}` : "mosaic";
  const line2 = `focus ${focus.x.toExponential(3)}, ${focus.y.toExponential(3)}`;
  const line3 = draft && draft.radius_m != null
    ? `sphere r=${(draft.radius_m * 1e6).toFixed(2)} µm`
    : `zoom ${(view.scale / Math.max(fitScale(), 1e-12)).toFixed(2)}× fit`;
  hud.textContent = `${line1}\n${line2}\n${line3}`;
}
function showTileMeta() {
  const t = currentTile();
  const list = filteredTiles();
  if (!t) {
    document.getElementById("tileCap").textContent = "No tiles";
    return;
  }
  const { pixel } = tileHalf(t);
  document.getElementById("tileCap").textContent =
    `#${t.index} ${t.phase}  mag=${t.mag}  hv=${t.hv ?? "?"} ${t.detector || ""}\n` +
    `stage ${Number(t.stage_x).toExponential(4)}, ${Number(t.stage_y).toExponential(4)}\n` +
    `pixel=${Number(pixel).toExponential(3)} m\n${t.path}`;
  document.getElementById("btnPrev").disabled = view.index <= 0;
  document.getElementById("btnNext").disabled = view.index >= list.length - 1;
}
function refreshView(keepView) {
  buildMosaic();
  if (!keepView) {
    if (view.focusStage) centerOnStage(view.focusStage.x, view.focusStage.y, CLICK_ZOOM);
    else fit();
  } else applyTransform();
  showTileMeta();
  renderFilm();
  renderCandList();
  drawOverlay();
}
function sizeOverlay() {
  const svg = document.getElementById("overlay");
  svg.setAttribute("width", world.widthPx);
  svg.setAttribute("height", world.heightPx);
  svg.style.width = world.widthPx + "px";
  svg.style.height = world.heightPx + "px";
}
function drawOverlay() {
  const svg = document.getElementById("overlay");
  let html = "";
  const draw = (lx, ly, r, color, w) => {
    html += `<circle cx="${lx}" cy="${ly}" r="${Math.max(r, 1)}" fill="none" stroke="${color}" stroke-width="${w}"/>`;
    html += `<circle cx="${lx}" cy="${ly}" r="2" fill="${color}"/>`;
  };
  if (draft && draft.lx != null) {
    draw(draft.lx, draft.ly, draft.r_layer || 0, "#5dffa8", 2 / Math.max(view.scale, 0.01));
  }
  for (const a of annotations) {
    if (a.kind !== "sphere" || a.stage_x == null) continue;
    const p = stageToLayer(a.stage_x, a.stage_y);
    const r = (a.radius_m != null) ? (a.radius_m * M_TO_PX) : 0;
    draw(p.x, p.y, r, "#ff6b6b", 1.5 / Math.max(view.scale, 0.01));
  }
  svg.innerHTML = html;
  const sc = document.getElementById("sphereCap");
  if (draft && draft.radius_m != null) {
    sc.textContent =
      `draft centre ${draft.stage_x.toExponential(4)}, ${draft.stage_y.toExponential(4)}\n` +
      `radius ${(draft.radius_m * 1e6).toFixed(3)} µm`;
    document.getElementById("btnSaveSphere").disabled = false;
  } else if (draft) {
    sc.textContent = "draft: set centre, drag to rim…";
    document.getElementById("btnSaveSphere").disabled = true;
  } else {
    sc.textContent = "No draft";
    document.getElementById("btnSaveSphere").disabled = true;
  }
}
function renderFilm() {
  const film = document.getElementById("film");
  const list = filteredTiles();
  const t = currentTile();
  film.innerHTML = "";
  list.forEach((tile, i) => {
    const im = document.createElement("img");
    im.src = tile.path;
    im.title = `#${tile.index} ${tile.phase} mag=${tile.mag}`;
    if (t && tile.path === t.path) im.className = "active";
    im.onclick = () => {
      view.index = i;
      centerOnStage(tile.stage_x, tile.stage_y, CLICK_ZOOM);
      showTileMeta();
      renderFilm();
    };
    film.appendChild(im);
  });
}
function renderCandList() {
  const ul = document.getElementById("candList");
  ul.innerHTML = "";
  (DATA.candidates || []).forEach((c) => {
    const li = document.createElement("li");
    li.textContent = `${c.label} · ${Number(c.score).toFixed(1)}`;
    li.onclick = () => openStage(c.stage_x, c.stage_y);
    ul.appendChild(li);
  });
  if (!(DATA.candidates || []).length)
    ul.innerHTML = "<li style='border:none;cursor:default;color:var(--muted)'>None yet</li>";
}
function renderAnnList() {
  const ul = document.getElementById("annList");
  ul.innerHTML = "";
  annotations.forEach((a) => {
    const li = document.createElement("li");
    if (a.kind === "sphere" && a.radius_m != null) {
      li.textContent = `${a.label} r=${(a.radius_m * 1e6).toFixed(2)}µm @ (${Number(a.stage_x).toExponential(2)}, ${Number(a.stage_y).toExponential(2)})`;
    } else {
      li.textContent = `${a.label} @ (${Number(a.stage_x).toExponential(2)}, ${Number(a.stage_y).toExponential(2)})`;
    }
    li.onclick = () => openStage(a.stage_x, a.stage_y);
    ul.appendChild(li);
  });
}
function setSphereMode(on) {
  sphereMode = on;
  document.getElementById("btnSphere").classList.toggle("active", on);
  document.getElementById("viewer").classList.toggle("sphere-mode", on);
}
function init() {
  document.getElementById("hdrMeta").textContent =
    `${DATA.run_name || ""} · ${DATA.specimen} seed=${DATA.seed} · ${(DATA.tiles||[]).length} tiles`;
  const ov = document.getElementById("overviewMini");
  if (DATA.overview_png) {
    ov.src = DATA.overview_png;
    ov.onclick = (ev) => {
      const s = overviewClickToStage(ev);
      if (s) openStage(s.x, s.y);
    };
  } else ov.style.display = "none";

  document.getElementById("btnPrev").onclick = () => {
    const list = filteredTiles();
    view.index = Math.max(0, view.index - 1);
    const t = list[view.index];
    if (t) centerOnStage(t.stage_x, t.stage_y, CLICK_ZOOM);
    showTileMeta(); renderFilm();
  };
  document.getElementById("btnNext").onclick = () => {
    const list = filteredTiles();
    view.index = Math.min(list.length - 1, view.index + 1);
    const t = list[view.index];
    if (t) centerOnStage(t.stage_x, t.stage_y, CLICK_ZOOM);
    showTileMeta(); renderFilm();
  };
  document.getElementById("phaseFilter").onchange = () => {
    mosaicBuiltFor = "";
    view.focusStage = null;
    view.index = 0;
    refreshView(false);
  };
  document.getElementById("btnFit").onclick = () => fit();
  document.getElementById("btnRecenter").onclick = () => {
    if (view.focusStage) centerOnStage(view.focusStage.x, view.focusStage.y, CLICK_ZOOM);
    else fit();
  };
  document.getElementById("btnSphere").onclick = () => setSphereMode(!sphereMode);
  document.getElementById("btnClearDraft").onclick = () => {
    draft = null; drawOverlay();
  };
  document.getElementById("btnSaveSphere").onclick = () => {
    const t = bestTileForStage(draft.stage_x, draft.stage_y) || currentTile();
    if (!draft || draft.radius_m == null || !t) return;
    annotations.push({
      kind: "sphere",
      label: document.getElementById("annLabel").value,
      note: document.getElementById("annNote").value,
      stage_x: draft.stage_x,
      stage_y: draft.stage_y,
      radius_m: draft.radius_m,
      tile_path: t.path,
      tile_index: t.index,
      mag: t.mag,
      pixel_m: tileHalf(t).pixel,
      ts: new Date().toISOString(),
    });
    draft = null;
    persist();
    drawOverlay();
  };

  const viewer = document.getElementById("viewer");
  viewer.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const rect = viewer.getBoundingClientRect();
    const cx = ev.clientX - rect.left;
    const cy = ev.clientY - rect.top;
    const factor = ev.deltaY < 0 ? 1.12 : 1 / 1.12;
    const fitS = fitScale();
    const newScale = Math.min(fitS * 80, Math.max(fitS * 0.25, view.scale * factor));
    const lx = (cx - view.x) / view.scale;
    const ly = (cy - view.y) / view.scale;
    view.scale = newScale;
    view.x = cx - lx * view.scale;
    view.y = cy - ly * view.scale;
    view.focusStage = viewCenterStage();
    selectTileAt(view.focusStage.x, view.focusStage.y);
    document.getElementById("stageCap").textContent =
      `zoom → X=${view.focusStage.x.toExponential(4)}  Y=${view.focusStage.y.toExponential(4)}`;
    applyTransform();
  }, { passive: false });

  viewer.addEventListener("mousedown", (ev) => {
    if (ev.button !== 0) return;
    if (sphereMode) {
      const L = clientToLayer(ev);
      const st = layerToStage(L.x, L.y);
      draft = { lx: L.x, ly: L.y, r_layer: 0, stage_x: st.x, stage_y: st.y, radius_m: 0 };
      drawingSphere = true;
      drawOverlay();
      ev.preventDefault();
      return;
    }
    draggingPan = true;
    dragLast = { x: ev.clientX, y: ev.clientY };
    viewer.classList.add("panning");
    ev.preventDefault();
  });
  window.addEventListener("mousemove", (ev) => {
    if (drawingSphere && draft) {
      const L = clientToLayer(ev);
      draft.r_layer = Math.hypot(L.x - draft.lx, L.y - draft.ly);
      draft.radius_m = draft.r_layer / M_TO_PX;
      drawOverlay();
      updateHud();
      return;
    }
    if (!draggingPan || !dragLast) return;
    view.x += ev.clientX - dragLast.x;
    view.y += ev.clientY - dragLast.y;
    dragLast = { x: ev.clientX, y: ev.clientY };
    view.focusStage = viewCenterStage();
    selectTileAt(view.focusStage.x, view.focusStage.y);
    document.getElementById("stageCap").textContent =
      `pan → X=${view.focusStage.x.toExponential(4)}  Y=${view.focusStage.y.toExponential(4)}`;
    applyTransform();
  });
  window.addEventListener("mouseup", () => {
    if (drawingSphere) {
      drawingSphere = false;
      drawOverlay();
    }
    draggingPan = false;
    dragLast = null;
    document.getElementById("viewer").classList.remove("panning");
  });

  window.addEventListener("keydown", (ev) => {
    if (ev.key === "s" || ev.key === "S") setSphereMode(!sphereMode);
    else if (ev.key === "ArrowRight") document.getElementById("btnNext").onclick();
    else if (ev.key === "ArrowLeft") document.getElementById("btnPrev").onclick();
    else if (ev.key === "Escape") { setSphereMode(false); draft = null; drawOverlay(); }
  });

  document.getElementById("btnExport").onclick = () => {
    const blob = new Blob([JSON.stringify({
      run: DATA.run_name, specimen: DATA.specimen, seed: DATA.seed, annotations
    }, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "annotations.json";
    a.click();
    URL.revokeObjectURL(a.href);
  };
  document.getElementById("btnImport").onclick = () => document.getElementById("importFile").click();
  document.getElementById("importFile").onchange = async (ev) => {
    const f = ev.target.files && ev.target.files[0];
    if (!f) return;
    try {
      const parsed = JSON.parse(await f.text());
      annotations = Array.isArray(parsed) ? parsed : (parsed.annotations || []);
      persist();
      drawOverlay();
    } catch (e) { alert("Import failed: " + e); }
  };

  if ((DATA.tiles || []).some(t => t.phase === "hires"))
    document.getElementById("phaseFilter").value = "hires";
  renderAnnList();
  refreshView(false);
  window.addEventListener("resize", () => {
    if (view.focusStage) centerOnStage(view.focusStage.x, view.focusStage.y, CLICK_ZOOM);
    else fit();
  });
}
init();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    raise SystemExit(main())
