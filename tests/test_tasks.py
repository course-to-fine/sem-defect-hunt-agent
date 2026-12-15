from sem_hunt.tasks import (
    TASKS,
    AnswerKind,
    get_task,
    scored_id,
)


def test_nine_tasks():
    assert len(TASKS) == 9


def test_particle_find_locate():
    t = get_task("try-hunt-particle-find")
    assert t.kind is AnswerKind.LOCATE
    assert t.answer_fields == ("x", "y")
    assert t.max_error == 2e-6


def test_scored_id_strips_try():
    assert scored_id("try-hunt-particle-find") == "hunt-particle-find"
    assert scored_id("hunt-particle-find") == "hunt-particle-find"


def test_unknown_task():
    try:
        get_task("try-hunt-nope")
        assert False, "expected KeyError"
    except KeyError as exc:
        assert "try-hunt-nope" in str(exc)


def test_measure_tasks_have_value():
    for tid in (
        "try-hunt-particle-size",
        "try-hunt-patch-unetched",
        "try-hunt-cone-angle",
    ):
        t = get_task(tid)
        assert t.kind is AnswerKind.MEASURE
        assert t.answer_fields == ("value",)
