"""Run engine calls off the UI thread (QThreadPool) with progress and a cancel hook.

Results come back through signals connected to slots of ``TaskRunner``, a
QObject living in the UI thread, so callbacks always run in the UI thread
(a plain Python callable connected to a cross-thread signal would run in the
worker thread). Exceptions are caught in the worker and handed to the error
callback; nothing escapes as a traceback window.

Progress and cancel: the job runs under ``doe.progress.watching``; the engine's
long loops report their fraction there (sent to the UI at most every
``PROGRESS_INTERVAL_S``) and the watcher raises ``Cancelled`` once ``cancel``
was called. ``cancel`` does not wait for the worker: it forgets the job's
callbacks at once (the UI is unlocked, ``on_cancel`` runs), so a result or an
error that still arrives later is dropped. Engine calls work on snapshots, so a
cancelled run leaves the project exactly as it was.

UI-thread continuation: when ``on_done`` returns a generator, the job stays
running and the generator is advanced one step per event-loop turn (the PDF
report is laid out and printed page by page in the UI thread this way, with
the event loop running between the steps). A step may yield a fraction (0..1)
for the progress bar or None. ``cancel`` closes the generator.
"""

from __future__ import annotations

import inspect
import itertools
import threading
import time
import traceback

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication

PROGRESS_INTERVAL_S = 0.05   # at most ~20 progress signals per second from a worker


class _Signals(QObject):
    done = Signal(int, object)
    failed = Signal(int, object, str)
    progress = Signal(int, float)


class _Job(QRunnable):
    def __init__(self, job_id: int, fn, signals: _Signals, cancel: threading.Event):
        super().__init__()
        self.job_id, self.fn, self.signals, self.cancel = job_id, fn, signals, cancel
        self._last = 0.0
        self.setAutoDelete(True)

    def _watch(self, fraction) -> None:  # worker thread, called from the engine loops
        if self.cancel.is_set():
            from doe.progress import Cancelled

            raise Cancelled()
        if fraction is not None:
            now = time.monotonic()
            if now - self._last >= PROGRESS_INTERVAL_S:
                self._last = now
                self.signals.progress.emit(self.job_id, float(fraction))

    def run(self) -> None:  # worker thread
        try:
            # imported here: ``doe`` pulls in numpy, which the start screen must not load (startup test)
            from doe import progress

            with progress.watching(self._watch):
                result = self.fn()
        except BaseException as e:  # noqa: BLE001 - reported to the UI, never re-raised
            self.signals.failed.emit(self.job_id, e, traceback.format_exc())
        else:
            self.signals.done.emit(self.job_id, result)


class _Entry:
    __slots__ = ("label", "on_done", "on_error", "on_cancel", "cancel", "steps")

    def __init__(self, label: str, on_done, on_error, on_cancel, cancel: threading.Event):
        self.label, self.on_done, self.on_error, self.on_cancel = label, on_done, on_error, on_cancel
        self.cancel = cancel
        self.steps = None   # the UI-thread continuation (a generator), once the worker is done


class TaskRunner(QObject):
    busy_changed = Signal(bool, str)
    progress_changed = Signal(float)   # fraction 0..1 of the running job

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pool = QThreadPool.globalInstance()
        self.signals = _Signals()
        self.signals.done.connect(self._on_done, Qt.QueuedConnection)
        self.signals.failed.connect(self._on_failed, Qt.QueuedConnection)
        self.signals.progress.connect(self._on_progress, Qt.QueuedConnection)
        self._ids = itertools.count(1)
        self._jobs: dict[int, _Entry] = {}
        self._step_timer = QTimer(self)
        self._step_timer.setSingleShot(True)
        self._step_timer.setInterval(0)
        self._step_timer.timeout.connect(self._advance)
        self.last_traceback = ""
        self.late_results = 0   # results or errors that arrived after their job was cancelled
        self._stopping: set[int] = set()   # cancelled jobs whose worker has not returned yet

    @property
    def busy(self) -> bool:
        return bool(self._jobs)

    @property
    def stopping(self) -> bool:
        """True while a cancelled job's worker still runs (until its next checkpoint or the end of
        its current numpy call). New jobs wait for it: two engine runs at once would share the
        non-thread-safe parts (matplotlib in the report build) and the CPU."""
        return bool(self._stopping)

    def run(self, label: str, fn, on_done, on_error, on_cancel=None) -> int:
        job_id = next(self._ids)
        cancel = threading.Event()
        self._register(job_id, _Entry(label, on_done, on_error, on_cancel, cancel))
        self.pool.start(_Job(job_id, fn, self.signals, cancel))
        return job_id

    def _register(self, job_id: int, entry: _Entry) -> None:
        self._jobs[job_id] = entry
        if len(self._jobs) == 1:
            QApplication.setOverrideCursor(Qt.WaitCursor)
        self.busy_changed.emit(True, entry.label)

    def _finish(self, job_id: int) -> _Entry | None:
        entry = self._jobs.pop(job_id, None)
        if entry is not None and not self._jobs:
            QApplication.restoreOverrideCursor()
            self.busy_changed.emit(False, "")
        return entry

    def cancel(self) -> bool:
        """Cancel every running job (the worker stops at its next checkpoint; whatever it still
        delivers is ignored). Returns True if a job was running."""
        if not self._jobs:
            return False
        for job_id in list(self._jobs):
            entry = self._jobs[job_id]
            entry.cancel.set()
            if entry.steps is not None:
                entry.steps.close()   # runs the generator's cleanup (a half-written file is removed)
            else:
                self._stopping.add(job_id)   # the worker returns later; its result is dropped
            self._finish(job_id)
            if entry.on_cancel is not None:
                entry.on_cancel()
        return True

    @Slot(int, float)
    def _on_progress(self, job_id: int, fraction: float) -> None:
        if job_id in self._jobs:
            self.progress_changed.emit(fraction)

    @Slot(int, object)
    def _on_done(self, job_id: int, result) -> None:
        entry = self._finish(job_id)   # the UI is unlocked before on_done runs (it may start a job)
        if entry is None:
            self.late_results += 1   # cancelled meanwhile: dropped
            self._stopping.discard(job_id)
            return
        try:
            steps = entry.on_done(result) if entry.on_done is not None else None
        except Exception as e:  # noqa: BLE001 - a display bug must not kill the app
            self.last_traceback = traceback.format_exc()
            if entry.on_error is not None:
                entry.on_error(e)
            return
        if inspect.isgenerator(steps):
            entry.steps = steps   # running again until the continuation is done or cancelled
            self._register(job_id, entry)
            self._step_timer.start()

    def _advance(self) -> None:
        """One step of each UI-thread continuation; the event loop runs between steps."""
        for job_id, entry in list(self._jobs.items()):
            if entry.steps is None:
                continue
            try:
                fraction = next(entry.steps)
            except StopIteration:
                self._finish(job_id)
                continue
            except Exception as e:  # noqa: BLE001 - shown as a Turkish message by on_error
                self.last_traceback = traceback.format_exc()
                self._finish(job_id)
                if entry.on_error is not None:
                    entry.on_error(e)
                continue
            if fraction is not None:
                self.progress_changed.emit(float(fraction))
        if any(e.steps is not None for e in self._jobs.values()):
            self._step_timer.start()

    @Slot(int, object, str)
    def _on_failed(self, job_id: int, exc, tb: str) -> None:
        entry = self._finish(job_id)
        if entry is None:
            self.late_results += 1   # cancelled meanwhile (usually the Cancelled exception itself)
            self._stopping.discard(job_id)
            return
        self.last_traceback = tb
        if entry.on_error is not None:
            entry.on_error(exc)

    def wait(self, timeout_s: float = 120.0) -> bool:
        """Process events until no job is running and no cancelled worker is left (tests and the
        self-test)."""
        end = time.monotonic() + timeout_s
        while (self.busy or self.stopping) and time.monotonic() < end:
            QApplication.processEvents()
            time.sleep(0.005)
        QApplication.processEvents()
        return not (self.busy or self.stopping)
