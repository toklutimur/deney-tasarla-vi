"""Optional progress and cancel hook for the long engine loops.

The long loops (D/I-optimal exchange, the candidate comparison, the
multi-start optimiser and Nelder-Mead, model refinement) call ``step`` and
``tick``. Without a watcher (the CLI, the library, every caller that does not
install one) both are one thread-local lookup and return: nothing else runs, no
random number is drawn, so results stay bit-identical.

A watcher is installed for the current thread with ``watching(callback)``.
``callback(fraction)`` receives the completed fraction of the whole run
(0..1) from ``step`` or ``None`` from a plain ``tick`` checkpoint, and may raise
to stop the run (the GUI raises ``Cancelled`` when the user presses İptal; the
caller then discards everything). ``part(i, n)`` maps the steps of a nested
loop into the i-th of n equal slices of the enclosing range, so the fraction
never runs backwards. Thread-local on purpose: a run in another thread (the
GUI's worker pool) never sees this thread's watcher.

Our choice: this is a user-interface aid only; it never
changes a computed value.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager

__all__ = ["Cancelled", "watching", "step", "tick", "part"]

_local = threading.local()


class Cancelled(Exception):
    """Raised by a watcher to stop a run; the partial result is discarded by the caller."""


@contextmanager
def watching(callback):
    """Install ``callback`` as this thread's watcher for the duration of the block."""
    previous = getattr(_local, "state", None)
    _local.state = [callback, 0.0, 1.0]   # callback, start and end of the current slice
    try:
        yield
    finally:
        _local.state = previous


def step(done, total) -> None:
    """``done`` of ``total`` units of the current slice are complete."""
    state = getattr(_local, "state", None)
    if state is None:
        return
    callback, lo, hi = state
    share = min(max(done / total, 0.0), 1.0) if total > 0 else 0.0
    callback(lo + (hi - lo) * share)


def tick() -> None:
    """A checkpoint without progress information (the watcher may still stop the run)."""
    state = getattr(_local, "state", None)
    if state is not None:
        state[0](None)


@contextmanager
def part(index, count):
    """Run the block as the ``index``-th of ``count`` equal slices of the current slice."""
    state = getattr(_local, "state", None)
    if state is None:
        yield
        return
    lo, hi = state[1], state[2]
    width = (hi - lo) / count if count > 0 else 0.0
    state[1], state[2] = lo + width * index, lo + width * (index + 1)
    try:
        step(0, 1)
        yield
    finally:
        state[1], state[2] = lo, hi
