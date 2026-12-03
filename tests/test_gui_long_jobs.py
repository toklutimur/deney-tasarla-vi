"""Long jobs: progress and İptal, the PDF report written in small UI-thread steps.

* ``doe.progress`` is a no-op without a watcher (results bit-identical; GUI == CLI is checked in
  ``test_gui_engine.py``); with one it reports a fraction that never runs backwards and stops
  the run when the watcher raises.
* İptal (status bar, Esc, the wizard) unlocks the window at once, leaves the project exactly as it
  was, says so in Turkish, and a result that arrives later is dropped.
* The PDF is written page by page with the event loop running between the steps; the longest
  UI-thread block of a 30-response report is bounded in CPU seconds of the UI thread, and the
  file is the same as ``QTextDocument.print_`` writes (creation time and document id aside).
"""

import os
import re
import threading
import time
import zlib

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

import numpy as np  # noqa: E402
from PySide6.QtCore import QSettings, QThreadPool, QTimer  # noqa: E402

from gui_support import dispose  # noqa: E402
from doe import progress  # noqa: E402
from doe.design.optimal import optimal_design  # noqa: E402
from doe.terms import expand_model  # noqa: E402
from doe_gui import engine, report  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow, copy_state  # noqa: E402
from doe_gui.texts import (CANDIDATES_CANCELLED, CANDIDATES_WAITING, GENERATE_CANCELLED,  # noqa: E402
                           STATUS_CANCELLED, STATUS_STOPPING)


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat), interactive=False)
    p = engine.example_project()
    engine.simulate_example_responses(p)
    w.set_project(p, None)
    yield w
    dispose(w)


def settle(app, n=4):
    for _ in range(n):
        app.processEvents()


def wait_until(app, cond, timeout=30.0):
    end = time.monotonic() + timeout
    while not cond() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)
    return cond()


def project_state(win):
    return copy_state(vars(win.project))


# --- the engine hook ----------------------------------------------------------------------------
def d_optimal(**kw):
    terms = expand_model("quadratic", 3)
    return optimal_design(3, terms, 14, levels=3, n_starts=6, seed=11, **kw)


def test_progress_hook_reports_and_changes_nothing():
    plain = d_optimal()
    seen = []
    with progress.watching(seen.append):
        watched = d_optimal()
    assert np.array_equal(plain.coded, watched.coded) and plain.info == watched.info   # bit-identical
    fractions = [f for f in seen if f is not None]
    assert None in seen and fractions, "the exchange loop must tick and the starts must report"
    assert fractions == sorted(fractions) and 0.0 <= fractions[0] and fractions[-1] < 1.0
    assert sorted(set(fractions)) == [s / 6 for s in range(6)]   # one step per start


def test_part_maps_nested_loops_into_slices_and_a_watcher_can_stop_the_run():
    seen = []
    with progress.watching(seen.append):
        for i in range(2):
            with progress.part(i, 2):
                progress.step(1, 2)
    assert seen == [0.0, 0.25, 0.5, 0.75]
    progress.step(1, 2)   # no watcher outside the block: nothing happens

    def stop(fraction):
        raise progress.Cancelled()

    with pytest.raises(progress.Cancelled), progress.watching(stop):
        d_optimal()


def test_watcher_is_per_thread():
    seen, other = [], []

    def run():
        d_optimal()
        other.append(True)

    with progress.watching(seen.append):
        t = threading.Thread(target=run)
        t.start()
        t.join(60)
    assert other == [True] and seen == []   # the other thread's run reported nothing here


@pytest.mark.parametrize("objective", ["screening", "characterization", "rsm", "robustness"])
def test_candidate_comparison_progress_never_runs_backwards(objective):
    """Review C1: the D-optimal candidates reported their starts in the whole range, so the bar of
    the comparison went 0 .. 0.75, 0 .. 0.75. Each candidate's build is now its own slice."""
    seen = []
    with progress.watching(seen.append):
        engine.candidate_designs(engine.example_project(), objective)
    fractions = [f for f in seen if f is not None]
    assert len(fractions) > 2 and fractions == sorted(fractions) and fractions[-1] <= 1.0, fractions


def test_optimisation_and_fit_progress_never_runs_backwards():
    """The other stepped engine paths a GUI job runs: fit, then optimise (the Optimizasyon job)."""
    p = engine.example_project()
    engine.simulate_example_responses(p)
    seen = []
    with progress.watching(seen.append):
        with progress.part(0, 2):
            fits = engine.fit_all(p)
        with progress.part(1, 2):
            engine.run_optimization(p, fits)
    fractions = [f for f in seen if f is not None]
    assert len(fractions) > 2 and fractions == sorted(fractions) and fractions[-1] <= 1.0


# --- İptal in the window ------------------------------------------------------------------------
def test_cancel_unlocks_keeps_the_project_and_drops_the_late_result(win, app):
    win.resize(1024, 700)
    win.show()
    win.go_to(4)
    settle(app)
    before = project_state(win)
    fits_before, opt_before = win.fits, win.opt_result
    release, started = threading.Event(), threading.Event()
    applied, errors, cancelled = [], [], []

    def job():
        started.set()
        release.wait(30)
        return "late"

    def apply(result):
        applied.append(result)
        win.project.name = "changed by the job"

    assert win.run_job("Uzun iş...", job, apply, errors.append, lambda: cancelled.append(True))
    assert wait_until(app, started.is_set)
    settle(app)
    assert win.tasks.busy and win.cancel_button.isVisible() and win.progress.isVisible()
    assert not win.editing_enabled()
    assert win.cancel_button.text() == "İptal"

    assert win.cancel_job()
    assert not win.tasks.busy and win.editing_enabled() and cancelled == [True]
    assert not win.cancel_button.isVisible() and not win.progress.isVisible()
    assert win.status_label.text() == STATUS_CANCELLED

    release.set()
    assert QThreadPool.globalInstance().waitForDone(30_000)
    settle(app, 10)
    assert applied == [] and errors == [] and win.tasks.late_results == 1
    assert project_state(win) == before and win.fits is fits_before and win.opt_result is opt_before
    assert not win.dirty and not win.cancel_job()   # nothing left to cancel


def test_no_new_job_while_a_cancelled_worker_still_runs(win, app):
    """Review N1: after İptal the old worker may run until its next checkpoint; a new job must not
    run beside it (matplotlib in two report builds at once is not thread-safe)."""
    release = threading.Event()
    assert win.run_job("Uzun iş...", lambda: release.wait(30), lambda r: None, lambda e: None)
    assert win.cancel_job() and win.tasks.stopping and not win.tasks.busy
    ran = []
    assert not win.run_job("Yeni iş...", lambda: ran.append(1), lambda r: None, lambda e: None)
    assert win.status_label.text() == STATUS_STOPPING and ran == []
    assert not win.tasks.wait(0.2)   # timed out: the cancelled worker is still running
    release.set()
    assert wait_until(app, lambda: not win.tasks.stopping)
    assert win.run_job("Yeni iş...", lambda: ran.append(1), lambda r: None, lambda e: None)
    assert win.tasks.wait(30) and ran == [1]


def test_cancel_stops_a_d_optimal_run_in_the_worker(win, app):
    """A real engine run stops at its next checkpoint: the worker ends long before the run would."""
    terms = expand_model("quadratic", 6)
    seen = []
    win.tasks.progress_changed.connect(seen.append)
    t0 = time.monotonic()
    assert win.run_job("Tasarım oluşturuluyor...",
                       lambda: optimal_design(6, terms, 40, levels=5, n_starts=200, seed=3),
                       lambda r: pytest.fail("a cancelled run must not deliver"), lambda e: pytest.fail(str(e)))
    assert wait_until(app, lambda: len(seen) >= 2, 60)   # running, with progress
    assert 0.0 <= seen[-1] < 0.5 and win.progress.maximum() > 0   # determinate bar
    assert win.cancel_job()
    assert QThreadPool.globalInstance().waitForDone(10_000)
    stopped = time.monotonic() - t0
    settle(app, 10)
    assert win.tasks.late_results == 1   # the Cancelled exception, dropped
    assert stopped < 30, stopped         # 200 starts take minutes


def test_cancel_during_optimisation_keeps_the_previous_optimum(win, app, monkeypatch):
    from doe_gui.pages.optimize_page import OptimizePage

    win.go_to(5)
    page = win.page(OptimizePage)
    page.run_optimize()
    assert win.tasks.wait(120) and win.opt_result is not None
    previous, before = win.opt_result, project_state(win)
    release = threading.Event()
    real = engine.run_optimization

    def slow(project, fits):
        release.wait(30)
        return real(project, fits)

    monkeypatch.setattr(engine, "run_optimization", slow)
    page.run_optimize()
    assert win.tasks.busy and not page.isEnabled()
    assert win.cancel_job() and page.isEnabled()
    release.set()
    assert QThreadPool.globalInstance().waitForDone(30_000)
    settle(app, 10)
    assert win.opt_result is previous and project_state(win) == before
    assert page.desir_label.text() == f"{previous['desirability']:.2f}"   # the page shows the pre-run state


def test_wizard_comparison_can_be_cancelled_and_recomputed(win, app, monkeypatch):
    from doe_gui import wizard as wizard_module

    wiz = win.open_wizard()
    if wiz.step != wizard_module.SELECT:
        wiz._show_step(wizard_module.SELECT)
    assert win.tasks.wait(120)
    release = threading.Event()
    real = engine.candidate_designs

    def slow(*a, **k):
        release.wait(30)
        return real(*a, **k)

    monkeypatch.setattr(engine, "candidate_designs", slow)
    wiz.compute_candidates()
    settle(app)
    assert wiz._busy and not wiz.cancel_btn.isHidden() and not wiz.busy_bar.isHidden()
    wiz.cancel_btn.click()
    assert not wiz._busy and not win.tasks.busy
    assert wiz.cancel_note.text() == CANDIDATES_CANCELLED and not wiz.cancel_note.isHidden()
    assert not wiz.retry_btn.isHidden() and wiz.cancel_btn.isHidden() and wiz.candidates is None
    assert wiz.candidate() is None   # nothing to choose: the pre-comparison state
    release.set()
    assert QThreadPool.globalInstance().waitForDone(30_000)
    settle(app, 10)
    assert wiz.candidates is None and wiz.candidate() is None   # the late list is not shown
    monkeypatch.setattr(engine, "candidate_designs", real)
    wiz.retry_btn.click()
    assert win.tasks.wait(120)
    assert wiz.candidates is not None and wiz.candidate() is not None and wiz.cancel_note.isHidden()


def test_wizard_waits_for_a_cancelled_comparison_and_then_starts_by_itself(win, app, monkeypatch):
    """Review N1/round 2: Yeniden hesapla while the cancelled worker still runs starts no second
    comparison beside it; the wizard says it will start by itself and does once the worker is gone.
    Leaving the step stops the automatic retry."""
    from doe_gui import wizard as wizard_module

    wiz = win.open_wizard()
    if wiz.step != wizard_module.SELECT:
        wiz._show_step(wizard_module.SELECT)
    assert win.tasks.wait(120)
    release = threading.Event()
    real = engine.candidate_designs
    calls = []

    def slow(*a, **k):
        calls.append(1)
        release.wait(30)
        return real(*a, **k)

    monkeypatch.setattr(engine, "candidate_designs", slow)
    wiz.compute_candidates()
    assert wait_until(app, lambda: calls == [1])
    wiz.cancel_btn.click()
    assert win.tasks.stopping
    wiz.retry_btn.click()
    settle(app)
    assert wiz.cancel_note.text() == CANDIDATES_WAITING and not wiz.cancel_note.isHidden()
    assert not win.tasks.busy and not wiz._busy and calls == [1]
    monkeypatch.setattr(engine, "candidate_designs", real)
    release.set()
    assert wait_until(app, lambda: wiz.candidates is not None, 60)   # the timer retry
    assert wiz.cancel_note.isHidden() and win.tasks.wait(60)

    # the retry is dropped once the user left the step
    monkeypatch.setattr(engine, "candidate_designs", slow)
    release.clear()
    calls.clear()
    wiz.compute_candidates()
    assert wait_until(app, lambda: calls == [1])
    wiz.cancel_btn.click()
    wiz.retry_btn.click()
    wiz._show_step(wizard_module.FACTORS)
    release.set()
    assert QThreadPool.globalInstance().waitForDone(30_000)
    end = time.monotonic() + 1.0
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    assert calls == [1] and not win.tasks.busy and wiz.candidates is None


def test_wizard_finish_cancelled_leaves_the_project(win, app, monkeypatch):
    from doe_gui import wizard as wizard_module

    before = project_state(win)
    wiz = win.open_wizard()
    for _ in range(4):
        if wiz.step < wizard_module.SELECT:
            wiz.next_btn.click()
            settle(app)
    assert win.tasks.wait(120) and wiz.candidate() is not None
    release = threading.Event()
    real = engine.generate_design

    def slow(p):
        release.wait(30)
        return real(p)

    monkeypatch.setattr(engine, "generate_design", slow)
    win.answers.append("yes")
    assert wiz.finish()
    win.cancel_job()
    release.set()
    assert QThreadPool.globalInstance().waitForDone(30_000)
    settle(app, 10)
    assert project_state(win) == before and win.wizard is wiz and wiz.isVisible()
    assert wiz.cancel_note.text() == GENERATE_CANCELLED and wiz.retry_btn.isHidden()


# --- the PDF report ------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def big_report(app):
    """A built report with 30 responses (2 example responses + 28 synthetic ones)."""
    p = engine.example_project()
    engine.simulate_example_responses(p)
    for i in range(28):
        p.responses.append({"name": f"R{i}", "unit": ""})
        for j, row in enumerate(p.worksheet):
            row[f"R{i}"] = row["Yield"] * (1 + 0.01 * i) + 0.3 * ((j * 7 + i) % 5)
    fits = engine.fit_all(p)
    assert len(fits) == 30
    return p, fits, report.build_report(p, fits, None, {})


def _streams(path):
    """Every stream of a PDF, decompressed where it is deflated; the metadata that changes from run
    to run (creation time, document id) removed."""
    data = path.read_bytes()
    out = []
    for m in re.finditer(rb"stream\r?\n", data):
        raw = data[m.end():data.find(b"endstream", m.end())]
        try:
            raw = zlib.decompressobj().decompress(raw)
        except zlib.error:
            pass
        out.append(re.sub(rb"(Date|uuid:|/ID \[)[^\n]*", b"", raw))
    rest = re.sub(rb"stream\r?\n.*?endstream", b"", data, flags=re.S)
    return out, re.sub(rb"/(CreationDate|ModDate) \([^)]*\)|/ID \[[^\]]*\]|/Length \d+", b"", rest)


def test_stepwise_pdf_is_the_same_as_print(big_report, tmp_path):
    from PySide6.QtCore import QMarginsF, QUrl
    from PySide6.QtGui import QFont, QImage, QPageLayout, QPageSize, QPdfWriter, QTextDocument

    from doe_gui import APP_NAME, __version__

    _, _, (html, images) = big_report
    ref = tmp_path / "print.pdf"
    doc = QTextDocument()
    doc.setDefaultFont(QFont("Segoe UI", 9))
    for name, png in images.items():
        doc.addResource(QTextDocument.ImageResource, QUrl(name), QImage.fromData(png, "PNG"))
    doc.setHtml(html)
    writer = QPdfWriter(str(ref))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageMargins(QMarginsF(14, 14, 14, 14), QPageLayout.Millimeter)
    writer.setTitle(doc.metaInformation(QTextDocument.DocumentTitle))
    writer.setCreator(f"{APP_NAME} {__version__}")
    doc.print_(writer)
    del writer
    new = report.save_report(html, images, tmp_path / "steps.pdf", page_marks=False)   # body only (1.6: header)
    assert ref.stat().st_size > 1_000_000 and _streams(new) == _streams(ref)
    assert not (tmp_path / "steps.pdf.tmp").exists()


def test_pdf_export_never_blocks_the_ui_thread_long(win, app, big_report, monkeypatch, tmp_path):
    """The longest UI-thread block while a 30-response report is exported, in CPU seconds of the UI
    thread (``thread_time``: the worker's CPU and other processes do not count). Measured on the
    dev machine: 1.8 s CPU in one piece with ``QTextDocument.print_`` (about 3 s wall), 0.09-0.16 s
    after (Windows ticks 15.6 ms). The limit 0.6 s catches the one-piece write with a 3x margin."""
    p, fits, built = big_report
    win.set_project(p, None)
    win.fits = fits
    monkeypatch.setattr(report, "build_report", lambda *a, **k: built)   # the build is the worker's
    ticks = []
    timer = QTimer()
    timer.setInterval(0)
    timer.timeout.connect(lambda: ticks.append(time.thread_time()))
    path = tmp_path / "big.pdf"
    timer.start()
    assert win.export_report(path)
    assert win.tasks.wait(120)
    timer.stop()
    assert win.last_report == path and path.stat().st_size > 1_000_000
    gaps = np.diff(ticks)
    assert len(ticks) > 50 and gaps.max() < 0.6, (len(ticks), gaps.max())


def test_cancel_while_the_pdf_is_written_leaves_no_file(win, app, big_report, monkeypatch, tmp_path):
    p, fits, built = big_report
    win.set_project(p, None)
    win.fits = fits
    monkeypatch.setattr(report, "build_report", lambda *a, **k: built)
    path = tmp_path / "big.pdf"
    assert win.export_report(path)
    assert wait_until(app, lambda: win.status_label.text() == "Rapor dosyası yazılıyor...", 60)
    settle(app, 3)
    assert win.tasks.busy and not win.cancel_button.isHidden()
    assert win.cancel_job()
    settle(app)
    assert not path.exists() and not (tmp_path / "big.pdf.tmp").exists() and win.last_report is None
    assert win.status_label.text() == STATUS_CANCELLED
