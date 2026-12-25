"""Run one slow function off the UI thread."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from waf_dns_inspector.core.errors import AppError

log = logging.getLogger(__name__)


class _Signals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _Task(QRunnable):
    def __init__(self, function: Callable[[], Any], signals: _Signals) -> None:
        super().__init__()
        self._function = function
        self._signals = signals

    def run(self) -> None:
        try:
            result = self._function()
        except AppError as exc:
            self._emit(self._signals.failed, str(exc))
        except Exception:
            log.exception("Background task failed")
            self._emit(self._signals.failed, "Something went wrong. Details are in the log folder.")
        else:
            self._emit(self._signals.done, result)

    @staticmethod
    def _emit(signal: Any, value: object) -> None:
        try:
            signal.emit(value)
        except RuntimeError:
            log.debug("The receiver was closed before the task ended")


def run_in_background(
    owner: QObject,
    function: Callable[[], Any],
    on_done: Callable[[Any], None],
    on_error: Callable[[str], None],
) -> None:
    """Callbacks run on the UI thread and are dropped if `owner` is destroyed."""
    signals = _Signals(owner)
    signals.done.connect(on_done)
    signals.failed.connect(on_error)
    signals.done.connect(signals.deleteLater)
    signals.failed.connect(signals.deleteLater)
    QThreadPool.globalInstance().start(_Task(function, signals))


def finish_background_work(timeout_ms: int = 15_000) -> bool:
    """Wait for running tasks before the storage they use is closed."""
    return QThreadPool.globalInstance().waitForDone(timeout_ms)
