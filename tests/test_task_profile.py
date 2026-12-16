"""Task profiles keep particle-find gates off the other tasks."""

from sem_hunt.staged_hunt import config_for_task, deep_hunt_config
from sem_hunt.task_profile import KeepRule, profile_for, side_length_m
from sem_hunt.tasks import AnswerKind


def test_particle_find_deep_profile_matches_deep_hunt_config():
    deep = deep_hunt_config(task_id="try-hunt-particle-find")
    cfg = config_for_task("try-hunt-particle-find", profile="deep")
    assert cfg.coarse_mag == deep.coarse_mag
    assert cfg.mid_mag == deep.mid_mag
    assert cfg.refine_mag == deep.refine_mag
    assert cfg.prefer_largest == deep.prefer_largest
    assert cfg.reject_geometry == deep.reject_geometry
    assert cfg.dual_detector_confirm == deep.dual_detector_confirm
    assert cfg.max_radius_px == deep.max_radius_px
    assert cfg.allow_classes == ("particle",)
    assert cfg.keep_rule == KeepRule.COMPACT_PARTICLE.value


def test_unetched_profile_is_a_square_measure():
    prof = profile_for("try-hunt-patch-unetched")
    assert prof.specimen == "metalens"
    assert prof.keep_rule is KeepRule.ANOMALOUS_SQUARE
    assert prof.answer_kind is AnswerKind.MEASURE
    assert prof.measures_length()
    assert "geometry" in prof.allow_classes
    cfg = config_for_task("try-hunt-patch-unetched", profile="deep")
    assert cfg.refine_mag == 400.0
    assert cfg.dual_detector_confirm is False
    assert cfg.max_radius_px == 160.0
    assert cfg.require_compact is False
    assert cfg.allow_classes == ("geometry", "other")


def test_etched_profile_reuses_the_square_and_locates():
    prof = profile_for("try-hunt-patch-etched")
    assert prof.keep_rule is KeepRule.ANOMALOUS_SQUARE
    assert prof.answer_kind is AnswerKind.LOCATE
    assert prof.measures_length() is False
    assert prof.specimen == "metalens"


def test_side_length_is_full_width():
    assert side_length_m(40.0, 1e-7) == 8e-6
