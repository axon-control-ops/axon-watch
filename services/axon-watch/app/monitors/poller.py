"""Durable background monitor polling loop (jitter, backoff, snapshot history)."""

from __future__ import annotations

import os
import random
import threading
from typing import Callable

from app.monitors import dashpro_monitor
from app.monitors.snapshot_store import record_background_snapshots

_STOP = threading.Event()
_THREAD: threading.Thread | None = None
_LOCK = threading.Lock()


def _float_env(name: str, default: float) -> float:
    try:
        return max(1.0, float(str(os.environ.get(name) or default).strip()))
    except ValueError:
        return default


def poll_enabled() -> bool:
    return str(os.environ.get("AXON_WATCH_MONITOR_POLL_ENABLED", "1")).strip().lower() not in {
        "0", "false", "no", "off",
    }


def next_delay(interval: float, failures: int, rand: Callable[[], float] = random.random) -> float:
    """Interval with up to 10% jitter; exponential backoff (capped 8x) after failures."""
    backoff = min(2 ** max(0, failures), 8)
    return interval * backoff * (1.0 + 0.1 * rand())


def poll_once() -> int:
    """Probe configured monitors and persist scoped shadow snapshots only.

    Phase 2 intentionally does not create tasks or call delivery adapters.  The
    scoped compatibility snapshot writer records only configured check IDs and does
    not create incident state or signals. The remaining transactional state/signal/
    outbox writer is still pending the accepted phase ordering decision.
    """
    records = dashpro_monitor.refresh_monitor_records()
    return record_background_snapshots(records)


def _loop(interval: float) -> None:
    failures = 0
    while not _STOP.is_set():
        try:
            poll_once()
            failures = 0
        except Exception:  # noqa: BLE001 - the loop must survive any probe failure
            failures += 1
        _STOP.wait(next_delay(interval, failures))


def start_poller() -> bool:
    global _THREAD
    if not poll_enabled():
        return False
    with _LOCK:
        if _THREAD is not None and _THREAD.is_alive():
            return False
        _STOP.clear()
        interval = _float_env("AXON_WATCH_MONITOR_POLL_INTERVAL_SECONDS", 60.0)
        _THREAD = threading.Thread(
            target=_loop, args=(interval,), name="axon-watch-monitor-poller", daemon=True
        )
        _THREAD.start()
    return True


def stop_poller() -> None:
    _STOP.set()
