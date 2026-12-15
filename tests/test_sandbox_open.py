"""Offline: sandbox open must call Client.session, never Client.start."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np

from sem_hunt.backends.twin import SemTwinSession


def test_open_sandbox_calls_session_not_start(monkeypatch):
    fake_session = MagicMock()
    fake_session.schema.return_value = {"controls": [], "actions": []}
    fake_session.get.return_value = {"stageX": 0.0}
    fake_session.acquire.return_value = (
        np.zeros((768, 1024), dtype=np.uint16),
        {"frameTime": 0.1, "hfw": 1e-4, "pixel": 1e-7},
    )

    fake_client = MagicMock()
    fake_client.session.return_value = fake_session
    fake_client.start.side_effect = AssertionError("must not start a challenge")

    monkeypatch.setattr(
        "sem_hunt.backends.twin.make_client",
        lambda **_kwargs: fake_client,
    )

    session = SemTwinSession.open_sandbox(specimen="demo", seed=42)
    assert session.mode == "sandbox"
    fake_client.session.assert_called_once_with(specimen="demo", seed=42)
    fake_client.start.assert_not_called()

    session.set(stageX=1e-6)
    fake_session.set.assert_called()
    image, readouts = session.acquire()
    assert image.shape == (768, 1024)
    assert "hfw" in readouts
    session.close()
    fake_session.close.assert_called()


def test_open_challenge_calls_start(monkeypatch):
    fake_session = MagicMock()
    fake_client = MagicMock()
    fake_client.start.return_value = fake_session

    monkeypatch.setattr(
        "sem_hunt.backends.twin.make_client",
        lambda **_kwargs: fake_client,
    )

    session = SemTwinSession.open_challenge("try-hunt-particle-find")
    assert session.mode == "challenge"
    fake_client.start.assert_called_once_with("try-hunt-particle-find")
    fake_client.session.assert_not_called()


def test_sandbox_submit_refused(monkeypatch):
    fake_session = SimpleNamespace(close=lambda: None)
    fake_client = SimpleNamespace(close=lambda: None)
    session = SemTwinSession(
        client=fake_client,
        _session=fake_session,
        mode="sandbox",
    )
    try:
        session.submit(x=0.0, y=0.0)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "sandbox" in str(exc).lower()
