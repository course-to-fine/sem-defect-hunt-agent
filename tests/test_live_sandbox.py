"""Live Bracara sandbox E2E — skipped without SEMTWIN_KEY / semtwin."""

from __future__ import annotations

import os

import pytest

from sem_hunt.backends.twin import load_dotenv

pytestmark = pytest.mark.live

load_dotenv()


def _require_live():
    pytest.importorskip("semtwin")
    if not os.environ.get("SEMTWIN_KEY"):
        pytest.skip("SEMTWIN_KEY not set")


def test_live_me_and_sandbox_acquire():
    _require_live()
    from sem_hunt.backends.twin import SemTwinSession, auth_me

    me = auth_me()
    assert isinstance(me, dict)
    assert me, "expected non-empty /v1/me payload"

    session = SemTwinSession.open_sandbox()
    assert session.mode == "sandbox"
    try:
        controls = dict(session.get_controls())
        stage_x = float(controls.get("stageX", 0.0))
        session.set(stageX=stage_x + 1e-6)
        image, readouts = session.acquire()
        assert image.ndim == 2
        assert image.shape == (768, 1024)
        assert "hfw" in readouts or "pixel" in readouts
    finally:
        session.close()
