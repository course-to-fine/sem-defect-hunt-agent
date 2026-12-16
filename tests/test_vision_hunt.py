"""VisionHuntPolicy: Claude locate contract, dry-run via mock projection."""

from sem_hunt.agent import run_scripted_hunt
from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.focus import AutoFocusStub
from sem_hunt.policy import ExploreStep, VisionHuntPolicy
from sem_hunt.staged_hunt import mock_planted_vision
from sem_hunt.trace import TraceLogger
from sem_hunt.types import Observation
from sem_hunt.vision_prompts import LOCATE_PROMPT_VERSION


def test_vision_hunt_finds_planted_particle(tmp_path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(particle_xy=plant)
    log = TraceLogger(tmp_path / "vision.jsonl", also_stdout=False)
    result = run_scripted_hunt(
        session,
        focus=AutoFocusStub(logger=log),
        policy=VisionHuntPolicy(
            mock_planted_vision(plant),
            logger=log,
            max_steps=50,
        ),
        logger=log,
    )
    session.close()
    assert result["ok"] is True
    assert abs(result["answer"]["x"] - plant[0]) < 1e-9
    assert abs(result["answer"]["y"] - plant[1]) < 1e-9
    policy_events = [e for e in log.events if e.kind == "policy"]
    assert policy_events
    assert all(e.payload.get("policy") == "VisionHuntPolicy" for e in policy_events)
    assert any(
        e.payload.get("prompt_version") == LOCATE_PROMPT_VERSION for e in policy_events
    )
    assert any(e.payload.get("n_hits") == 1 for e in policy_events)


def test_vision_hunt_recovers_before_locate():
    calls = {"n": 0}

    def _vision(gray, spec, readouts):
        del gray, spec, readouts
        calls["n"] += 1
        return [], {}, "{}"

    policy = VisionHuntPolicy(_vision, max_steps=5)
    session = FakeSEMSession()
    session.set(tilt=0.2, wd=11.2e-3)
    image, readouts = session.acquire()
    action = policy.next(session, Observation(image=image, readouts=readouts))
    session.close()
    assert isinstance(action, ExploreStep)
    assert action.controls["tilt"] == 0.0
    assert action.controls["rot"] == 0.0
    assert action.controls["srot"] == 0.0
    assert action.controls["focus"] == 11.2e-3
    assert calls["n"] == 0
