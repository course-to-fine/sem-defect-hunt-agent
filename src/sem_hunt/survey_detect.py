"""Offline contaminant detection on survey tiles (beads / splatters).

Classical CV only (numpy + Pillow): compact bright islands with size and
circularity gates. Writes original / highlight / compare PNGs plus a gallery.
Does not open a twin session or start a challenge.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from sem_hunt.survey_map import Candidate
from sem_hunt.survey_review import build_review_html

_DEFAULT_MIN_RADIUS_PX = 8.0
_DEFAULT_MAX_RADIUS_PX = 100.0
_DEFAULT_MIN_CIRCULARITY = 0.15
_DEFAULT_BRIGHT_Z = 2.5
_DEFAULT_BG_FRAC = 0.20  # large local window so big beads stay bright vs substrate
_DEFAULT_MAX_ASPECT = 3.5  # reject long MEMS bars (bbox max/min)
_MAGENTA = np.array([255, 64, 220], dtype=np.float64)
_YELLOW = np.array([255, 230, 40], dtype=np.float64)


@dataclass(frozen=True)
class Blob:
    """One compact bright contaminant in image pixels."""

    u: float  # column
    v: float  # row
    radius_px: float
    area: int
    circularity: float
    score: float
    kind: str = "bead"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def gray_to_rgb8(image: np.ndarray) -> np.ndarray:
    """Stretch grayscale (any dtype) to uint8 RGB for display."""
    g = np.asarray(image, dtype=np.float64)
    lo, hi = np.percentile(g, (1.0, 99.5))
    if hi <= lo:
        lo, hi = float(g.min()), float(g.max())
    if hi <= lo:
        hi = lo + 1.0
    n = np.clip((g - lo) / (hi - lo), 0.0, 1.0)
    u8 = np.rint(n * 255.0).astype(np.uint8)
    return np.stack([u8, u8, u8], axis=-1)


def _box_mean(image: np.ndarray, win: int) -> np.ndarray:
    """Separable box mean via integral image (odd win preferred)."""
    img = np.asarray(image, dtype=np.float64)
    w = max(3, int(win) | 1)
    pad = w // 2
    padded = np.pad(img, pad, mode="edge")
    # Integral image (inclusive prefix).
    ii = np.pad(padded, ((1, 0), (1, 0)), mode="constant")
    np.cumsum(ii[1:, 1:], axis=0, out=ii[1:, 1:])
    np.cumsum(ii[1:, 1:], axis=1, out=ii[1:, 1:])
    h, wd = img.shape[:2]
    # Window sum for each pixel using inclusion-exclusion.
    r0 = np.arange(h)
    c0 = np.arange(wd)
    rr, cc = np.meshgrid(r0, c0, indexing="ij")
    y0, x0 = rr, cc
    y1, x1 = rr + w, cc + w
    sums = ii[y1, x1] - ii[y0, x1] - ii[y1, x0] + ii[y0, x0]
    return sums / float(w * w)


def _binary_close(mask: np.ndarray, radius: int = 2) -> np.ndarray:
    """Dilate then erode with a square SE (merges bead facets / gaps)."""
    m = np.asarray(mask, dtype=bool)
    r = max(1, int(radius))
    # Dilate
    h, w = m.shape
    padded = np.pad(m, r, mode="constant", constant_values=False)
    dil = np.zeros_like(m)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            dil |= padded[r + dy : r + dy + h, r + dx : r + dx + w]
    # Erode
    padded = np.pad(dil, r, mode="constant", constant_values=True)
    out = np.ones_like(m, dtype=bool)
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out &= padded[r + dy : r + dy + h, r + dx : r + dx + w]
    return out


def _label_components(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """4-connected component labels (1..n). Returns (labels, n_labels).

    Iterates only True pixels (bright masks are sparse).
    """
    h, w = mask.shape
    ys, xs = np.where(mask)
    if ys.size == 0:
        return np.zeros((h, w), dtype=np.int32), 0
    # Map (y,x) → provisional id via flat index in sparse list.
    parent = np.arange(ys.size, dtype=np.int32)

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = int(parent[a])
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    index_of: dict[tuple[int, int], int] = {}
    for i, (y, x) in enumerate(zip(ys.tolist(), xs.tolist())):
        index_of[(y, x)] = i
        for ny, nx in ((y, x - 1), (y - 1, x)):
            j = index_of.get((ny, nx))
            if j is not None:
                union(i, j)

    roots = np.array([find(i) for i in range(ys.size)], dtype=np.int32)
    uniq, inv = np.unique(roots, return_inverse=True)
    labels = np.zeros((h, w), dtype=np.int32)
    labels[ys, xs] = inv + 1
    return labels, int(uniq.size)


def detect_contaminants(
    image: np.ndarray,
    *,
    min_radius_px: float = _DEFAULT_MIN_RADIUS_PX,
    max_radius_px: float = _DEFAULT_MAX_RADIUS_PX,
    min_circularity: float = _DEFAULT_MIN_CIRCULARITY,
    bright_z: float = _DEFAULT_BRIGHT_Z,
    bg_frac: float = _DEFAULT_BG_FRAC,
    max_aspect: float = _DEFAULT_MAX_ASPECT,
) -> list[Blob]:
    """Find compact bright contaminants (beads / splatters) in a SEM tile.

    Runs the heavy mask work at half resolution, then scales blob geometry
    back to full-frame pixels (beads ≥8 px stay well resolved).
    """
    img_full = np.asarray(image, dtype=np.float64)
    if img_full.ndim != 2:
        raise ValueError("detect_contaminants expects a 2D grayscale image")
    # Half-res for speed; scale radii accordingly.
    img = img_full[::2, ::2]
    scale_xy = 2.0
    h, w = img.shape
    min_r = float(min_radius_px) / scale_xy
    max_r = float(max_radius_px) / scale_xy
    win = max(15, int(round(min(h, w) * float(bg_frac))) | 1)
    bg = _box_mean(img, win)
    resid = img - bg
    med_r = float(np.median(resid))
    mad_r = float(np.median(np.abs(resid - med_r))) + 1e-6
    scale_r = 1.4826 * mad_r
    med_g = float(np.median(img))
    mad_g = float(np.median(np.abs(img - med_g))) + 1e-6
    scale_g = 1.4826 * mad_g
    mask_local = resid >= (med_r + float(bright_z) * scale_r)
    mask_global = img >= (med_g + float(bright_z) * scale_g)
    mask = _binary_close(mask_local | mask_global, radius=1)
    labels, nlab = _label_components(mask)
    z_local = (resid - med_r) / scale_r
    z_global = (img - med_g) / scale_g
    zmap = np.maximum(z_local, z_global)
    blobs: list[Blob] = []
    min_area = max(1, int(round(math.pi * min_r**2)))
    max_area = int(round(math.pi * max_r**2))
    for lab in range(1, nlab + 1):
        ys, xs = np.where(labels == lab)
        area = int(ys.size)
        if area < min_area or area > max_area:
            continue
        bb_w = float(xs.max() - xs.min() + 1)
        bb_h = float(ys.max() - ys.min() + 1)
        aspect = max(bb_w, bb_h) / max(min(bb_w, bb_h), 1.0)
        if aspect > float(max_aspect):
            continue
        extent = area / max(bb_w * bb_h, 1.0)
        border = np.zeros(area, dtype=bool)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            yy = ys + dy
            xx = xs + dx
            out = (yy < 0) | (yy >= h) | (xx < 0) | (xx >= w)
            inside = ~out
            neigh = np.zeros(area, dtype=np.int32)
            neigh[inside] = labels[yy[inside], xx[inside]]
            border |= out | (neigh != lab)
        peri = max(int(border.sum()), 1)
        circularity = float((4.0 * math.pi * area) / (peri * peri))
        compact = circularity >= float(min_circularity) or (
            extent >= 0.40 and aspect <= 2.2 and circularity >= 0.08
        )
        if not compact:
            continue
        u = float(xs.mean()) * scale_xy
        v = float(ys.mean()) * scale_xy
        radius_px = float(math.sqrt(area / math.pi)) * scale_xy
        z_mean = float(zmap[ys, xs].mean())
        kind = "bead" if (circularity >= 0.20 or extent >= 0.5) and radius_px <= 55 else "splatter"
        blobs.append(
            Blob(
                u=u,
                v=v,
                radius_px=radius_px,
                area=int(round(area * scale_xy * scale_xy)),
                circularity=circularity,
                score=z_mean,
                kind=kind,
            )
        )
    blobs.sort(key=lambda b: b.score, reverse=True)
    return blobs


def blobs_to_stage(
    tile: dict[str, Any],
    blobs: list[Blob],
) -> list[dict[str, Any]]:
    """Map blob pixel centres to stage metres (twin geometry)."""
    h = int((tile.get("shape") or [768, 1024])[0])
    w = int((tile.get("shape") or [768, 1024])[1])
    pixel = float(tile.get("pixel") or 0.0)
    hfw = float(tile.get("hfw") or 0.0)
    if pixel <= 0 and hfw > 0:
        pixel = hfw / max(w, 1)
    if pixel <= 0:
        raise ValueError("tile missing pixel/hfw for stage mapping")
    sx0 = float(tile["stage_x"])
    sy0 = float(tile["stage_y"])
    cx, cy = w / 2.0, h / 2.0
    out: list[dict[str, Any]] = []
    for b in blobs:
        out.append(
            {
                **b.as_dict(),
                "stage_x": sx0 - (b.u - cx) * pixel,
                "stage_y": sy0 - (b.v - cy) * pixel,
                "radius_m": b.radius_px * pixel,
                "tile_index": tile.get("index"),
                "tile_path": tile.get("path"),
                "mag": tile.get("mag"),
            }
        )
    return out


def _disk_mask(h: int, w: int, u: float, v: float, r: float) -> np.ndarray:
    yy, xx = np.ogrid[:h, :w]
    return (xx - u) ** 2 + (yy - v) ** 2 <= r**2


def _ring_mask(h: int, w: int, u: float, v: float, r: float, thickness: float = 1.5) -> np.ndarray:
    yy, xx = np.ogrid[:h, :w]
    d2 = (xx - u) ** 2 + (yy - v) ** 2
    r_out = r + thickness
    r_in = max(0.0, r - thickness)
    return (d2 <= r_out**2) & (d2 >= r_in**2)


def render_highlight(
    gray: np.ndarray,
    blobs: list[Blob],
    *,
    fill_alpha: float = 0.35,
) -> np.ndarray:
    """RGB uint8 with magenta fill + yellow contour on contaminants."""
    base = gray_to_rgb8(gray).astype(np.float64)
    h, w = gray.shape[:2]
    for b in blobs:
        fill = _disk_mask(h, w, b.u, b.v, b.radius_px)
        ring = _ring_mask(h, w, b.u, b.v, b.radius_px)
        base[fill] = (1.0 - fill_alpha) * base[fill] + fill_alpha * _MAGENTA
        base[ring] = _YELLOW
    return np.clip(np.rint(base), 0, 255).astype(np.uint8)


def paint_blobs_rgb(
    rgb: np.ndarray,
    blobs_uvr: list[tuple[float, float, float]],
    *,
    fill_alpha: float = 0.35,
    ring_thickness: float = 1.5,
) -> np.ndarray:
    """Paint (u, v, radius_px) blobs onto an RGB image."""
    base = np.asarray(rgb, dtype=np.float64).copy()
    h, w = base.shape[:2]
    for u, v, r in blobs_uvr:
        fill = _disk_mask(h, w, u, v, r)
        ring = _ring_mask(h, w, u, v, r, thickness=ring_thickness)
        base[fill] = (1.0 - fill_alpha) * base[fill] + fill_alpha * _MAGENTA
        base[ring] = _YELLOW
    return np.clip(np.rint(base), 0, 255).astype(np.uint8)


def render_mosaic_highlights(
    overview_rgb: np.ndarray,
    overview_meta: dict[str, Any],
    hits: list[dict[str, Any]],
) -> np.ndarray:
    """Full-sample overview with every contaminant marked (stage_stitch meta)."""
    if overview_meta.get("mode") != "stage_stitch":
        raise ValueError("render_mosaic_highlights requires overview_meta.mode=stage_stitch")
    m_per_px = float(overview_meta["m_per_px"])
    x_max = float(overview_meta["x_max"])
    y_max = float(overview_meta["y_max"])
    blobs_uvr: list[tuple[float, float, float]] = []
    for h in hits:
        sx = float(h["stage_x"])
        sy = float(h["stage_y"])
        rm = float(h.get("radius_m") or 0.0)
        if rm <= 0 and h.get("radius_px") is not None and h.get("mag"):
            # Fallback: approx from pixel size at mag if radius_m missing.
            rm = float(h["radius_px"]) * (0.127 / float(h["mag"]) / 1024.0)
        u = (x_max - sx) / m_per_px
        v = (y_max - sy) / m_per_px
        r = max(rm / m_per_px, 2.0)
        blobs_uvr.append((u, v, r))
    # Slightly thicker rings on the overview so marks stay visible when zoomed out.
    return paint_blobs_rgb(overview_rgb, blobs_uvr, fill_alpha=0.45, ring_thickness=2.0)


def _save_rgb(path: Path, rgb: np.ndarray) -> None:
    Image.fromarray(np.asarray(rgb, dtype=np.uint8), mode="RGB").save(path)


def _gallery_html(
    run_name: str,
    entries: list[dict[str, Any]],
    n_blobs: int,
    *,
    mosaic_name: str | None = "mosaic_highlight.png",
) -> str:
    mosaic_block = ""
    if mosaic_name:
        mosaic_block = (
            f'<section class="mosaic"><h2>Full mosaic</h2>'
            f'<a href="{mosaic_name}"><img src="{mosaic_name}" '
            f'alt="mosaic with all contaminants"/></a></section>'
        )
    cards = []
    for e in entries:
        cards.append(
            f'<figure><a href="{e["highlight"]}"><img src="{e["highlight"]}" '
            f'alt="highlight {e["stem"]}"/></a>'
            f'<figcaption>{e["stem"]} · {e["n_blobs"]} hit(s) · '
            f'mag={e.get("mag", "?")}</figcaption></figure>'
        )
    body = "\n".join(cards) if cards else "<p>No tiles with contaminants.</p>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/>
<title>Contaminant detect — {run_name}</title>
<style>
  body {{ margin: 1rem; background: #0e1014; color: #eceff3;
    font-family: ui-sans-serif, system-ui, sans-serif; }}
  h1 {{ font-size: 1.1rem; }} h2 {{ font-size: 0.85rem; color: #8b939e;
    text-transform: uppercase; letter-spacing: 0.04em; }}
  .meta {{ color: #8b939e; font-size: 0.85rem; }}
  .legend span {{ display: inline-block; width: 0.85rem; height: 0.85rem;
    border-radius: 2px; vertical-align: middle; margin-right: 0.25rem; }}
  .mag {{ background: #ff40dc; }} .yel {{ background: #ffe628; }}
  .mosaic {{ margin: 1rem 0 1.5rem; background: #171a21; border: 1px solid #2a303c;
    border-radius: 6px; padding: 0.5rem; }}
  .mosaic img {{ width: 100%; max-width: 1100px; height: auto;
    image-rendering: pixelated; background: #000; display: block; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
    gap: 0.75rem; margin-top: 0.5rem; }}
  figure {{ margin: 0; background: #171a21; border: 1px solid #2a303c;
    border-radius: 6px; padding: 0.4rem; }}
  .grid img {{ width: 100%; height: auto; image-rendering: pixelated; background: #000; }}
  figcaption {{ font-size: 0.72rem; color: #8b939e; margin-top: 0.3rem;
    font-family: ui-monospace, monospace; }}
</style></head><body>
<h1>Contaminant detect — {run_name}</h1>
<p class="meta">{n_blobs} blob(s) across {len(entries)} tile(s) with hits</p>
<p class="legend meta"><span class="mag"></span>magenta fill ·
<span class="yel"></span>yellow contour</p>
{mosaic_block}
<h2>Candidate tiles (zoom)</h2>
<div class="grid">
{body}
</div>
</body></html>
"""


def run_detect(
    run_dir: Path | str,
    *,
    phase: str = "hires",
    out_subdir: str = "detect",
    min_radius_px: float = _DEFAULT_MIN_RADIUS_PX,
    max_radius_px: float = _DEFAULT_MAX_RADIUS_PX,
    min_circularity: float = _DEFAULT_MIN_CIRCULARITY,
    bright_z: float = _DEFAULT_BRIGHT_Z,
    update_map: bool = True,
) -> dict[str, Any]:
    """Detect contaminants in ``run_dir`` tiles; write highlights + mosaic."""
    run_dir = Path(run_dir)
    map_path = run_dir / "map.json"
    data = json.loads(map_path.read_text(encoding="utf-8"))
    tiles = [t for t in (data.get("tiles") or []) if t.get("phase") == phase]
    if not tiles:
        tiles = [t for t in (data.get("tiles") or []) if t.get("phase") in (None, "overview")]
    out_dir = run_dir / out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)

    all_hits: list[dict[str, Any]] = []
    gallery_entries: list[dict[str, Any]] = []
    detect_opts = dict(
        min_radius_px=min_radius_px,
        max_radius_px=max_radius_px,
        min_circularity=min_circularity,
        bright_z=bright_z,
    )

    for t in tiles:
        path = run_dir / str(t.get("path") or "")
        if not path.is_file():
            continue
        gray = np.asarray(Image.open(path))
        if gray.ndim == 3:
            gray = gray[..., 0]
        blobs = detect_contaminants(gray, **detect_opts)
        staged = blobs_to_stage(t, blobs)
        all_hits.extend(staged)
        if not blobs:
            continue
        stem = f"t{int(t.get('index') or 0):04d}"
        high_name = f"{stem}_highlight.png"
        _save_rgb(out_dir / high_name, render_highlight(gray, blobs))
        gallery_entries.append(
            {
                "stem": stem,
                "highlight": high_name,
                "n_blobs": len(blobs),
                "mag": t.get("mag"),
            }
        )

    all_hits.sort(key=lambda h: float(h.get("score") or 0.0), reverse=True)
    candidates_path = out_dir / "candidates.json"
    candidates_path.write_text(
        json.dumps(
            {
                "run": run_dir.name,
                "phase": phase,
                "n_hits": len(all_hits),
                "opts": detect_opts,
                "hits": all_hits,
            },
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )

    mosaic_name: str | None = None
    overview_meta = data.get("overview_meta") or {}
    overview_path = run_dir / "overview.png"
    if overview_meta.get("mode") == "stage_stitch" and overview_path.is_file():
        ov = np.asarray(Image.open(overview_path))
        if ov.ndim == 2:
            ov_rgb = gray_to_rgb8(ov)
        elif ov.shape[-1] == 4:
            ov_rgb = ov[..., :3]
        else:
            ov_rgb = ov
        mosaic_rgb = render_mosaic_highlights(ov_rgb, overview_meta, all_hits)
        mosaic_name = "mosaic_highlight.png"
        _save_rgb(out_dir / mosaic_name, mosaic_rgb)

    gallery_path = out_dir / "gallery.html"
    gallery_path.write_text(
        _gallery_html(
            run_dir.name,
            gallery_entries,
            len(all_hits),
            mosaic_name=mosaic_name,
        ),
        encoding="utf-8",
    )

    if update_map:
        # Replace noisy mosaic-wide candidates with compact blob hits.
        new_cands = [
            Candidate(
                stage_x=float(h["stage_x"]),
                stage_y=float(h["stage_y"]),
                score=float(h["score"]),
                label=str(h.get("kind") or "bead"),
                tile_index=h.get("tile_index"),
                tile_path=h.get("tile_path"),
                note=json.dumps(
                    {
                        "radius_m": h.get("radius_m"),
                        "radius_px": h.get("radius_px"),
                        "circularity": h.get("circularity"),
                        "area": h.get("area"),
                    },
                    default=str,
                )[:200],
            ).as_dict()
            for h in all_hits
        ]
        data["candidates"] = new_cands
        notes = list(data.get("notes") or [])
        notes.append(
            f"contaminant detect: {len(all_hits)} blob(s) from phase={phase} "
            f"(min_r={min_radius_px:g}px max_r={max_radius_px:g}px "
            f"circ≥{min_circularity:g})"
        )
        data["notes"] = notes
        map_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        try:
            build_review_html(run_dir)
        except Exception:  # noqa: BLE001
            pass

    summary: dict[str, Any] = {
        "ok": True,
        "out": str(out_dir),
        "n_hits": len(all_hits),
        "n_tiles_with_hits": len(gallery_entries),
        "gallery": str(gallery_path),
        "candidates": str(candidates_path),
    }
    if mosaic_name:
        summary["mosaic"] = str(out_dir / mosaic_name)
    return summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sem-hunt-survey-detect",
        description=(
            "Offline contaminant detection on survey tiles "
            "(compact bright blobs → color highlights). No twin session."
        ),
    )
    p.add_argument(
        "--from-map",
        type=Path,
        required=True,
        help="Survey run dir (or map.json) with tiles/.",
    )
    p.add_argument("--phase", default="hires", help="Tile phase to scan (default hires).")
    p.add_argument("--out-subdir", default="detect")
    p.add_argument("--min-radius-px", type=float, default=_DEFAULT_MIN_RADIUS_PX)
    p.add_argument("--max-radius-px", type=float, default=_DEFAULT_MAX_RADIUS_PX)
    p.add_argument("--min-circularity", type=float, default=_DEFAULT_MIN_CIRCULARITY)
    p.add_argument("--bright-z", type=float, default=_DEFAULT_BRIGHT_Z)
    p.add_argument(
        "--no-update-map",
        action="store_true",
        help="Do not rewrite map.json candidates / review.html.",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    src = Path(args.from_map)
    run_dir = src if src.is_dir() else src.parent
    if not (run_dir / "map.json").is_file():
        print(json.dumps({"ok": False, "error": f"missing map.json in {run_dir}"}), file=sys.stderr)
        return 1
    try:
        summary = run_detect(
            run_dir,
            phase=args.phase,
            out_subdir=args.out_subdir,
            min_radius_px=args.min_radius_px,
            max_radius_px=args.max_radius_px,
            min_circularity=args.min_circularity,
            bright_z=args.bright_z,
            update_map=not args.no_update_map,
        )
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
