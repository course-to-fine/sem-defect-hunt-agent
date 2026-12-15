from sem_hunt.agent import run_scripted_hunt
from sem_hunt.backends.fake import FakeSEMSession
from sem_hunt.focus import AutoFocusStub
from sem_hunt.policy import BlobHuntPolicy
from sem_hunt.trace import TraceLogger


def test_blob_hunt_finds_planted_particle(tmp_path):
    plant = (12e-6, -35e-6)
    session = FakeSEMSession(particle_xy=plant)
    log = TraceLogger(tmp_path / "blob.jsonl", also_stdout=False)
    result = run_scripted_hunt(
        session,
        focus=AutoFocusStub(logger=log),
        policy=BlobHuntPolicy(logger=log, max_steps=50),
        logger=log,
    )
    session.close()
    assert result["ok"] is True
    assert any(e.kind == "policy" for e in log.events)
    assert any(
        e.payload.get("policy") == "BlobHuntPolicy" for e in log.events if e.kind == "policy"
    )
