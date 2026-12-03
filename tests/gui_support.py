"""Teardown helpers shared by the GUI tests.

Tests run without an event loop, so ``deleteLater()`` never fires on its own: every closed main
window (with its pages, charts and wizard) stayed alive until the end of the session, and every
later theme switch or style polish walked all of them. ``dispose`` deletes a window at once and
flushes the other deferred deletes (message boxes, dialogs) posted during the test.
"""

from __future__ import annotations

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent


def flush_deletes() -> None:
    """Run the pending ``deleteLater()`` calls now."""
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)


def dispose(win) -> None:
    """Finish the window's jobs, close it without the save question and delete it now."""
    if win is None or not shiboken6.isValid(win):
        flush_deletes()
        return
    win.tasks.wait(60)
    win.discard_wizard()
    win.dirty = False
    win.close()
    shiboken6.delete(win)
    flush_deletes()
