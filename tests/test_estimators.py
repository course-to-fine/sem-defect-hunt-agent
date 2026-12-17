"""Edge, angle, and locate estimators. No vision half-width."""

from __future__ import annotations

import math

import numpy as np

from sem_hunt.estimators import (
    PILLAR_HEIGHT_M,
    contract_for,
    feature_centre_and_extent,
    fit_edges,
    fit_sidewall,
    length_axis,
    mag_for_fine,
    mag_for_square_frame,
    mag_for_half,
    mag_for_span,
    tolerance_px,
)


def _square(span: int = 160, width: int = 256, height: int = 128) -> np.ndarray:
    image = np.full((height, width), 4000.0)
    x0 = (width - span) // 2
    image[:, x0 : x0 + span] = 42000.0
    image[20:height - 20, x0 : x0 + span] = 42000.0
    return image


def test_length_is_the_edge_span_not_a_radius():
    pixel = 2.0e-7
    image = _square()
    fit = fit_edges(image, axis="u", pixel_m=pixel, mag=800.0)
    assert fit is not None
    assert fit.as_dict(tolerance=0.03, frame="measure.png")["estimator"] == "edge_fit"
    assert abs(fit.value_m - fit.span_px * pixel) < 1e-12
    # A vision half-width of 98 px is a different number.
    assert abs(fit.value_m - 2.0 * 98.0 * pixel) > 1e-6
    assert fit.beats(0.03)
    payload = fit.as_dict(tolerance=0.03, frame="measure.png")
    assert abs(payload["tolerance_px"] - tolerance_px(0.03, fit.span_px)) < 1e-9
    assert abs(payload["error_m"] - fit.uncertainty_px() * pixel) < 1e-15


def test_square_uses_vertical_edges_and_particle_uses_a_vertical_chord():
    assert length_axis("try-hunt-patch-unetched") == "u"
    assert length_axis("try-hunt-particle-size") == "v"
    assert contract_for("try-hunt-patch-unetched") == "length"
    assert contract_for("try-hunt-particle-find") == "locate"
    assert contract_for("try-hunt-cone-angle") == "angle"


def test_square_between_brighter_pillars_is_the_centred_pair():
    image = np.full((192, 1024), 12000.0)
    image[:, 40:360] = 40000.0
    image[:, 900:] = 45000.0
    image[:, 460:560] = 28000.0
    fit = fit_edges(image, axis="u", pixel_m=6e-7, mag=200.0)
    assert fit is not None
    assert 90.0 < fit.span_px < 110.0
    assert abs(0.5 * (fit.edge_a + fit.edge_b) - 512.0) < 20.0


def test_thin_margin_is_still_an_edge():
    image = np.full((192, 1024), 14000.0)
    image[:, 36:988] = 32000.0
    fit = fit_edges(image, axis="u", pixel_m=1e-7, mag=2000.0)
    assert fit is not None
    assert fit.clipped is False
    assert 930.0 < fit.span_px < 970.0


def test_grain_inside_a_wide_square_is_not_the_span():
    rng = np.random.default_rng(0)
    image = np.full((192, 1024), 14000.0)
    image[:, 270:790] = 30000.0
    image += rng.normal(0.0, 800.0, size=image.shape)
    fit = fit_edges(image, axis="u", pixel_m=1e-7, mag=1000.0)
    assert fit is not None
    assert 500.0 < fit.span_px < 540.0


def test_clipped_square_is_not_a_length():
    image = np.full((64, 128), 4000.0)
    image[:, :] = 42000.0
    image[:, 10:] = 42000.0
    image[:, :4] = 4000.0
    fit = fit_edges(image, axis="u", pixel_m=1e-7, mag=400.0)
    assert fit is not None
    assert fit.clipped is True


def test_unetched_zooms_raise_magnification():
    mid = mag_for_half(mag=200.0, span_px=97.0, n_px=1024)
    fine = mag_for_fine(mag=mid, span_px=512.0, n_px=1024)
    assert 200.0 < mid < fine


def test_square_frame_stops_at_half_the_width():
    # 1024×768. Half of 1024 is 512.
    aimed = mag_for_square_frame(mag=200.0, span_px=101.5, width=1024, height=768)
    assert aimed is not None
    assert abs(aimed - 200.0 * (512.0 / 101.5)) < 1e-6
    # The live mid crop (487 px) is already about half the width. Do not zoom in.
    assert mag_for_square_frame(mag=1008.0, span_px=486.8, width=1024, height=768) is None
    # A square that fills the width must zoom back out, not in.
    backed = mag_for_square_frame(mag=1786.0, span_px=860.0, width=1024, height=768)
    assert backed is not None and backed < 1786.0


def test_mag_moves_toward_the_margin_and_stops_when_filled():
    raised = mag_for_span(mag=200.0, span_px=40.0, n_px=1024)
    assert raised is not None and raised > 200.0
    assert mag_for_span(mag=200.0, span_px=1024 - 1 - 64, n_px=1024) is None


def test_angle_is_atan_of_the_rim_run():
    height, width = 192, 256
    image = np.full((height, width), 6000.0)
    cy, cx = height / 2.0, width / 2.0
    yy, xx = np.ogrid[:height, :width]
    radius = np.hypot(xx - cx, yy - cy)
    image[(radius <= 40.0) & (radius >= 20.0)] = 40000.0
    image[radius < 20.0] = 14000.0
    pixel = 1.0e-7
    fit = fit_sidewall(image, pixel_m=pixel, mag=2500.0)
    assert fit is not None and fit.separable
    expected = math.atan(fit.run_m / PILLAR_HEIGHT_M)
    assert abs(fit.value_rad - expected) < 1e-12
    assert fit.error_rad() > 0.0
    assert abs(fit.uncertainty_ratio() - fit.error_rad() / abs(fit.value_rad)) < 1e-12
    assert fit.as_dict(tolerance=0.10, frame="measure.png")["error_rad"] == fit.error_rad()
    # Not a diameter and not a vision half-width.
    assert fit.run_px < 30.0
    assert abs(fit.value_rad - 2.0 * fit.run_px * pixel) > 1e-6


def test_two_edges_are_not_a_sidewall():
    image = np.full((64, 128), 5000.0)
    image[16:48, 40:90] = 40000.0
    fit = fit_sidewall(image, pixel_m=1e-7, mag=1000.0)
    assert fit is not None
    assert fit.separable is False
    assert fit.as_dict(tolerance=0.10, frame="measure.png")["value"] is None


def test_locate_extent_comes_from_the_frame():
    image = np.full((64, 96), 1000.0)
    image[24:40, 40:56] = 50000.0
    found = feature_centre_and_extent(image)
    assert found is not None
    _u, _v, extent = found
    assert extent >= 15.0
