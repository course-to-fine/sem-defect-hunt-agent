"""Task profiles carry the specimen and the vision cue, not a mag ladder."""

from sem_hunt.staged_hunt import config_for_task, deep_hunt_config
from sem_hunt.task_profile import KeepRule, profile_for
from sem_hunt.tasks import AnswerKind


def test_profiles_share_one_search_config():
    particle = config_for_task("try-hunt-particle-find", profile="deep")
    square = config_for_task("try-hunt-patch-unetched", profile="deep")
    cone = config_for_task("try-hunt-cone-angle", profile="deep")
    deep = deep_hunt_config(task_id="try-hunt-particle-find")
    assert particle.coarse_mag == square.coarse_mag == cone.coarse_mag == deep.coarse_mag
    assert particle.mid_mag == square.mid_mag == cone.mid_mag
    assert particle.refine_mag == square.refine_mag == cone.refine_mag
    assert particle.burn_to_target is False
    assert square.burn_to_target is False
    assert particle.allow_classes == ("particle",)
    assert particle.keep_rule == KeepRule.COMPACT_PARTICLE.value
    assert square.allow_classes == ("geometry", "other")
    assert square.require_compact is False


def test_unetched_profile_is_a_square_measure():
    prof = profile_for("try-hunt-patch-unetched")
    assert prof.specimen == "metalens"
    assert prof.keep_rule is KeepRule.ANOMALOUS_SQUARE
    assert prof.answer_kind is AnswerKind.MEASURE
    assert "geometry" in prof.allow_classes
    assert not hasattr(prof, "coarse_mag")
    assert not hasattr(prof, "max_radius_px")


def test_etched_profile_is_the_same_square_and_locates():
    etched = profile_for("try-hunt-patch-etched")
    unetched = profile_for("try-hunt-patch-unetched")
    assert etched.keep_rule is KeepRule.ANOMALOUS_SQUARE
    assert etched.answer_kind is AnswerKind.LOCATE
    assert etched.specimen == unetched.specimen == "metalens"
    assert etched.allow_classes == unetched.allow_classes
