from sem_hunt.agent import run_scripted_hunt
from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.focus import AutoFocusStub, NullFocus
from sem_hunt.policy import ScriptedCoarseFine
from sem_hunt.trace import TraceLogger


def test_fake_session_grades_locate():
    plant = (12e-6, -35e-6)
    s = FakeSEMSession(particle_xy=plant)
    bad = s.submit(x=0.0, y=0.0)
    assert bad["ok"] is False
    good = s.submit(x=plant[0], y=plant[1])
    assert good["ok"] is True
    s.close()


def test_scripted_dry_run_finds_particle(tmp_path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(particle_xy=plant)
    log = TraceLogger(tmp_path / "t.jsonl", also_stdout=False)
    result = run_scripted_hunt(
        session,
        focus=AutoFocusStub(logger=log),
        policy=ScriptedCoarseFine(target_xy=plant, logger=log),
        logger=log,
    )
    session.close()
    assert result["ok"] is True
    kinds = [e.kind for e in log.events]
    assert "focus" in kinds
    assert "acquire" in kinds
    assert "submit" in kinds
    assert (tmp_path / "t.jsonl").read_text(encoding="utf-8").count("\n") >= 5


def test_null_focus_noop(tmp_path):
    session = FakeSEMSession()
    log = TraceLogger(tmp_path / "n.jsonl", also_stdout=False)
    NullFocus(logger=log).run(session)
    assert session.actions_used == 0
    assert log.events[0].kind == "focus"
