"""Pause/cancel control and the rate limiter shared by all workers."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable


class ExecutionControl:
    """Thread-safe pause, resume and cancel flags for one inspection."""

    def __init__(self) -> None:
        self.cancel_event = threading.Event()
        self._running = threading.Event()
        self._running.set()

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    @property
    def paused(self) -> bool:
        return not self._running.is_set()

    def pause(self) -> None:
        self._running.clear()

    def resume(self) -> None:
        self._running.set()

    def cancel(self) -> None:
        self.cancel_event.set()
        self._running.set()  # release workers that wait on a pause

    def wait_while_paused(self) -> None:
        self._running.wait()


class RateLimiter:
    """Guarantees a minimum interval between query starts across all threads."""

    def __init__(self, interval_s: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._interval = interval_s
        self._clock = clock
        self._lock = threading.Lock()
        self._last_start: float | None = None

    def acquire(self, control: ExecutionControl) -> bool:
        """Block until a query may start. Returns False when cancelled.

        The lock is held while waiting on purpose: starts are handed out one at
        a time, so a late wake-up can never shorten the next interval. A waiter
        behind the lock leaves quickly on cancel because the holder does too.
        """
        with self._lock:
            while not control.cancelled:
                control.wait_while_paused()
                now = self._clock()
                due = now if self._last_start is None else self._last_start + self._interval
                if now >= due:
                    if control.paused or control.cancelled:
                        continue
                    self._last_start = now
                    return True
                control.cancel_event.wait(due - now)
            return False
