"""Thin SemTwin session wrapper (requires ``uv sync --group live``)."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from sem_hunt.geometry import stage_xy_from_readouts

DEFAULT_URL = "https://virtual-sem-hackathon.bracara-photonics.com"


def load_dotenv(path: Path | str = ".env") -> None:
    """Load KEY=VALUE lines into os.environ if not already set (no dependency)."""
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = val


def _resolve_url_key(
    url: str | None, key: str | None
) -> tuple[str, str]:
    resolved_url = url or os.environ.get("SEMTWIN_URL", DEFAULT_URL)
    resolved_key = key or os.environ.get("SEMTWIN_KEY")
    if not resolved_key:
        raise RuntimeError(
            "SEMTWIN_KEY is not set. Copy .env.example → .env and export the operator key."
        )
    return resolved_url, resolved_key


# twin-api.md: ``busy`` / ``capacity`` / ``rate_limited`` → sleep Retry-After, retry.
RETRY_STATUSES = (429, 503)
RETRY_CODES = ("busy", "capacity", "rate_limited")
DEFAULT_RETRY_ATTEMPTS = 6
DEFAULT_RETRY_MAX_SLEEP_S = 30.0


def retry_delay_s(
    exc: BaseException,
    attempt: int,
    *,
    max_sleep_s: float = DEFAULT_RETRY_MAX_SLEEP_S,
) -> float | None:
    """Seconds to wait before retrying ``exc``, or ``None`` when it is not retryable.

    Retryable means the server refused the request outright (429 / 503), so the
    request was not applied and repeating it cannot double-spend an action.
    """
    status = getattr(exc, "status", None)
    code = getattr(exc, "code", None)
    if status not in RETRY_STATUSES and code not in RETRY_CODES:
        return None
    hinted = getattr(exc, "retry_after", None)
    if hinted is not None:
        try:
            return min(max(float(hinted), 0.0), float(max_sleep_s))
        except (TypeError, ValueError):
            pass
    return min(2.0 * (2 ** max(0, int(attempt))), float(max_sleep_s))


def with_retry(
    request: Any,
    *,
    attempts: int = DEFAULT_RETRY_ATTEMPTS,
    sleep: Any = time.sleep,
    max_sleep_s: float = DEFAULT_RETRY_MAX_SLEEP_S,
) -> Any:
    """Wrap ``Client.request`` so busy / rate-limit refusals are retried.

    Other errors (422 refusals, 409 run state, 404) propagate at once. After
    ``attempts`` tries the last error propagates.
    """

    def _request(method: str, path: str, **kw: Any) -> Any:
        for attempt in range(max(1, int(attempts))):
            try:
                return request(method, path, **kw)
            except Exception as exc:  # noqa: BLE001 — filtered by retry_delay_s
                delay = retry_delay_s(exc, attempt, max_sleep_s=max_sleep_s)
                if delay is None or attempt + 1 >= max(1, int(attempts)):
                    raise
                print(
                    f"[twin] {exc}; retry {attempt + 1}/{int(attempts) - 1} "
                    f"in {delay:.0f} s",
                    file=sys.stderr,
                    flush=True,
                )
                sleep(delay)
        raise RuntimeError("unreachable")  # pragma: no cover

    return _request


def make_client(*, url: str | None = None, key: str | None = None) -> Any:
    """Build an authenticated ``semtwin.Client`` whose requests retry when busy."""
    try:
        from semtwin import Client  # type: ignore[import-untyped]
    except ImportError as exc:
        raise ImportError(
            "semtwin is not installed; run: uv sync --group live"
        ) from exc
    resolved_url, resolved_key = _resolve_url_key(url, key)
    client = Client(resolved_url, resolved_key)
    client.request = with_retry(client.request)
    return client


def auth_me(*, url: str | None = None, key: str | None = None) -> dict[str, Any]:
    """Authenticated ``GET /v1/me`` (team / operator)."""
    client = make_client(url=url, key=key)
    try:
        me = client.me()
    finally:
        close = getattr(client, "close", None)
        if callable(close):
            close()
    if hasattr(me, "model_dump"):
        return me.model_dump()
    if isinstance(me, Mapping):
        return dict(me)
    return {"me": me}


class SemTwinSession:
    """Wraps ``semtwin`` sandbox or challenge session behind ``SemSession``.

    Prefer :meth:`open_sandbox` for Phase 1 validation. Challenge
    :meth:`open_challenge` / constructor with a challenge id calls
    ``Client.start`` and must not be used until Phase 2+.
    """

    # Values applied by the most recent ``set`` (after instrument clamping).
    last_applied: Mapping[str, Any] = {}

    def __init__(
        self,
        challenge: str | None = None,
        *,
        url: str | None = None,
        key: str | None = None,
        specimen: str | None = None,
        seed: int | None = None,
        client: Any | None = None,
        _session: Any | None = None,
        mode: str | None = None,
    ) -> None:
        if _session is not None and client is not None and mode is not None:
            self._client = client
            self._session = _session
            self._mode = mode
            self._actions_used = 0
            self._instrument_s = 0.0
            self._wall_t0 = time.monotonic()
            return

        self._client = make_client(url=url, key=key)
        if challenge is None:
            self._session = self._client.session(specimen=specimen, seed=seed)
            self._mode = "sandbox"
        else:
            self._session = self._client.start(challenge)
            self._mode = "challenge"
        self._actions_used = 0
        self._instrument_s = 0.0
        self._wall_t0 = time.monotonic()

    @classmethod
    def open_sandbox(
        cls,
        *,
        url: str | None = None,
        key: str | None = None,
        specimen: str | None = None,
        seed: int | None = None,
        client: Any | None = None,
    ) -> SemTwinSession:
        """Open a sandbox session (``POST /v1/sessions``). Never starts a challenge."""
        c = client or make_client(url=url, key=key)
        session = c.session(specimen=specimen, seed=seed)
        return cls(
            client=c,
            _session=session,
            mode="sandbox",
        )

    @classmethod
    def open_challenge(
        cls,
        challenge: str,
        *,
        url: str | None = None,
        key: str | None = None,
        client: Any | None = None,
        restart: bool = False,
    ) -> SemTwinSession:
        """Start or resume a challenge run (``Client.start``). Phase 2+ only.

        When ``restart`` is True (practice only), ``POST .../restart`` first —
        opens a new sample/session with a fresh budget.
        """
        c = client or make_client(url=url, key=key)
        if restart:
            c.request("POST", f"/v1/challenges/{challenge}/restart")
        session = c.start(challenge)
        return cls(
            client=c,
            _session=session,
            mode="challenge",
        )

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def actions_used(self) -> int:
        return self._actions_used

    @property
    def time_s_used(self) -> float:
        """Sandbox: instrument frame/wait seconds. Challenge: wall since open.

        Defect Hunt ``timing: wall`` — governor adds phase-2 prior separately.
        """
        if self._mode == "challenge":
            return float(time.monotonic() - self._wall_t0)
        return float(self._instrument_s)

    @property
    def instrument_s_used(self) -> float:
        return float(self._instrument_s)

    def twin_state(self) -> Mapping[str, Any] | None:
        state_fn = getattr(self._session, "state", None)
        if not callable(state_fn):
            return None
        try:
            payload = state_fn()
        except Exception:  # noqa: BLE001
            return None
        return dict(payload) if isinstance(payload, Mapping) else None

    def schema(self) -> Mapping[str, Any]:
        return self._session.schema()

    def get_controls(self) -> Mapping[str, Any]:
        return self._session.get()

    def set(self, **controls: float) -> Mapping[str, Any]:
        """Set controls. Returns the values the instrument applied.

        The twin clamps out-of-range values silently, so the applied value can
        differ from the request (stage travel is the case that matters).
        """
        reply = self._session.set(**controls)
        self._actions_used += 1
        applied = reply.get("applied") if isinstance(reply, Mapping) else None
        self.last_applied = dict(applied) if isinstance(applied, Mapping) else {}
        return self.last_applied

    def wait(self, seconds: float) -> None:
        self._session.wait(seconds)
        self._instrument_s += float(seconds)

    def act(self, name: str) -> None:
        self._session.act(name)
        self._actions_used += 1

    def acquire(self) -> tuple[np.ndarray, Mapping[str, float]]:
        image, readouts = self._session.acquire()
        # Local accounting only; server does not charge an action for wait/image.
        self._instrument_s += float(readouts.get("frameTime", 0.1) or 0.1)
        out = dict(readouts)
        # Readouts report the stage as ``stage: {x, y}``. Mirror it under the
        # control names so callers read the actual position, not the request.
        xy = stage_xy_from_readouts(out)
        if xy is not None:
            out.setdefault("stageX", xy[0])
            out.setdefault("stageY", xy[1])
        return image, out

    def submit(self, **answer: float) -> Mapping[str, Any]:
        if self._mode == "sandbox":
            raise RuntimeError("submit is not allowed on a sandbox session")
        result = self._session.submit(**answer)
        self._actions_used += 1
        if hasattr(result, "model_dump"):
            return result.model_dump()
        if isinstance(result, Mapping):
            return dict(result)
        return {"result": result}

    def give_up(self) -> Mapping[str, Any]:
        """End a challenge run with zero score (not valid on sandbox)."""
        if self._mode == "sandbox":
            raise RuntimeError("give_up is not allowed on a sandbox session")
        give_up = getattr(self._session, "give_up", None)
        if not callable(give_up):
            raise RuntimeError("underlying session has no give_up()")
        result = give_up()
        if hasattr(result, "model_dump"):
            return result.model_dump()
        if isinstance(result, Mapping):
            return dict(result)
        return {"result": result}

    def close(self) -> None:
        """Release local resources.

        Sandbox: ``DELETE`` the twin session. Challenge runs must end via
        ``submit`` / ``give_up`` — calling ``DELETE`` returns 409, so skip it.
        """
        if self._mode == "sandbox":
            close = getattr(self._session, "close", None)
            if callable(close):
                close()
        client_close = getattr(self._client, "close", None)
        if callable(client_close):
            client_close()


def ping_info(url: str | None = None) -> dict[str, Any]:
    """Unauthenticated ``GET /v1/info`` connectivity smoke."""
    import json
    import urllib.request

    base = (url or os.environ.get("SEMTWIN_URL", DEFAULT_URL)).rstrip("/")
    req = urllib.request.Request(
        f"{base}/v1/info",
        headers={"User-Agent": "sem-hunt/0.1 (+practice-ping)"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.load(resp)
