"""Report (HTML / PDF): the right numbers, charts embedded, project text escaped."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings  # noqa: E402

from doe_gui import APP_NAME, engine, report  # noqa: E402
from doe_gui.about import credit_line  # noqa: E402
from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.pages.base import fmt  # noqa: E402
from doe_gui.project import Project  # noqa: E402

EVIL = "<img src=x onerror=alert(1)>&<b>x</b>"


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture(scope="module")
def example(app):
    p = engine.example_project()
    fits = engine.fit_all(p)
    return p, fits, engine.run_optimization(p, fits)


def pdf_text(path) -> str:
    QtPdf = pytest.importorskip("PySide6.QtPdf")
    doc = QtPdf.QPdfDocument()
    assert doc.load(str(path)) == QtPdf.QPdfDocument.Error.None_
    return "\n".join(doc.getAllText(i).text() for i in range(doc.pageCount()))


def test_html_report_has_the_engine_numbers(example, tmp_path):
    p, fits, opt = example
    path = report.write_report(p, fits, opt, tmp_path / "r.html")
    html = path.read_text(encoding="utf-8")
    for name, fr in fits.items():
        s = fr.model.summary
        for key in ("R2", "Q2", "model_validity", "reproducibility"):
            assert f">{fmt(s[key])}<" in html, (name, key)
        for c in fr.model.coefficients:
            assert f">{fmt(c['coef'])}<" in html
        assert f">{fmt(fr.model.anova['regression']['SS'])}<" in html
    assert f"Toplam istenebilirlik: {opt['desirability']:.2f}" in html
    assert f"%{100 * opt['monte_carlo']['probability_of_failure']:.2f}" in html
    for k, v in opt["x_natural"].items():
        assert f">{fmt(float(v))}<" in html
    assert f">{fmt(p.design_result['diagnostics']['d_efficiency'])}<" in html
    # every chart embedded, no external reference: 1 summary + 2 per response + 2 contours + sweet spot
    assert html.count('src="data:image/png;base64,') == 1 + 2 * len(fits) + 2 + 1
    assert 'src="chart' not in html
    for section in ("Özet", "Faktörler ve yanıtlar", "Tasarım değerlendirmesi", "Çalışma tablosu", "ANOVA",
                    "En iyi ayarlar", "Hata olasılığı (Monte Carlo)", "Sweet spot"):
        assert section in html


def test_pdf_report_is_readable_turkish(example, tmp_path):
    p, fits, opt = example
    path = report.write_report(p, fits, opt, tmp_path / "r.pdf")
    data = path.read_bytes()
    assert data.startswith(b"%PDF") and len(data) > 50_000
    assert b"/FontFile2" in data or b"/FontFile3" in data  # fonts embedded
    assert data.count(b"/Subtype /Image") >= 1 + 2 * len(fits)
    text = pdf_text(path)
    for word in ("Özet", "Tekrarlanabilirlik", "Çalışma tablosu", "Hata olasılığı", "Sıcaklık"):
        assert word in text, word
    assert fmt(fits["Yield"].model.summary["Q2"]) in text
    assert not (tmp_path / "r.pdf.tmp").exists()


def evil_project() -> Project:
    p = engine.example_project()
    p.name = EVIL
    p.notes = EVIL
    old = "Temperature"
    p.factors[0]["name"], p.factors[0]["unit"] = EVIL, "<i>u</i>"
    for r in p.worksheet:
        r[EVIL] = r.pop(old)
    p.optimizer["monte_carlo"]["distributions"][EVIL] = p.optimizer["monte_carlo"]["distributions"].pop(old)
    p.responses[0]["unit"] = "<script>alert(2)</script>"
    p.worksheet[0]["exp_name"] = EVIL  # 1.3: the exp name is user text too
    p.worksheet[1]["include"] = False
    return p


def test_report_escapes_project_text(app, tmp_path):
    p = evil_project()
    fits = engine.fit_all(p)
    opt = engine.run_optimization(p, fits)
    html = report.write_report(p, fits, opt, tmp_path / "e.html").read_text(encoding="utf-8")
    assert "&lt;img src=x onerror=alert(1)&gt;&amp;&lt;b&gt;x&lt;/b&gt;" in html
    for raw in ("<img src=x", "<b>x</b>", "<script>", "<i>u</i>"):
        assert raw not in html
    assert "<td>Hariç</td>" in html and "1 deney 'Hariç' işaretli" in html.replace("&#x27;", "'")
    text = pdf_text(report.write_report(p, fits, opt, tmp_path / "e.pdf"))
    assert EVIL in text  # shown literally, not interpreted


def test_report_before_fit_and_from_the_window(app, tmp_path):
    win = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    try:
        assert win.report_reason() and not win.report_action.isEnabled()
        assert not win.export_report(tmp_path / "none.pdf")
        assert win.messages[-1][0] == "Rapor oluşturulamadı" and not (tmp_path / "none.pdf").exists()
        assert win.open_example()
        assert win.report_action.isEnabled()
        assert win.export_report(tmp_path / "early.html")  # no fit yet: still a report
        assert win.tasks.busy  # built in the worker thread: the window stays responsive
        assert win.tasks.wait(300) and win.last_report == tmp_path / "early.html"
        html = (tmp_path / "early.html").read_text(encoding="utf-8")
        assert "Model henüz uydurulmadı" in html and "Temperature" in html
        assert win.export_report(tmp_path / "early.pdf") and win.tasks.wait(300)
        assert win.last_report == tmp_path / "early.pdf" and not win.messages[1:]
        pages = _page_texts(tmp_path / "early.pdf")   # the window's export has the page marks (1.6)
        assert all(f"Sayfa {i} / {len(pages)}" in t for i, t in enumerate(pages, 1))
        # a report overtaken by an edit is not written (stale result rule)
        assert win.export_report(tmp_path / "stale.pdf")
        win.project.notes = "değişti"
        assert win.tasks.wait(300) and not (tmp_path / "stale.pdf").exists() and win.last_report is None
    finally:
        dispose(win)


# --- 1.6: page header (title with the project name, date) and 'Sayfa n / N' footer -----------------
def _page_texts(path) -> list[str]:
    QtPdf = pytest.importorskip("PySide6.QtPdf")
    doc = QtPdf.QPdfDocument()
    assert doc.load(str(path)) == QtPdf.QPdfDocument.Error.None_
    return [doc.getAllText(i).text() for i in range(doc.pageCount())]


def test_pdf_pages_have_header_and_page_n_of_n_and_the_same_body(example, tmp_path):
    from datetime import datetime

    p, fits, opt = example
    p.name = EVIL
    html, images = report.build_report(p, fits, opt)
    marked = _page_texts(report.save_report(html, images, tmp_path / "m.pdf"))
    plain = _page_texts(report.save_report(html, images, tmp_path / "p.pdf", page_marks=False))
    n = len(marked)
    assert n == len(plain) >= 3
    today = f"{datetime.now():%d.%m.%Y}"
    title = "".join(f"{APP_NAME} raporu: {EVIL}".split())
    credit = "".join(credit_line().split())   # bottom left of every marked page
    for i, (m, q) in enumerate(zip(marked, plain), 1):
        assert f"Sayfa {i} / {n}" in m.splitlines(), (i, m.splitlines()[-3:])
        m, q = "".join(m.split()), "".join(q.split())
        assert m.count(title) == q.count(title) + 1 and m.count(today) == q.count(today) + 1   # plain text
        assert m.count(credit) == q.count(credit) + 1
        m = m.replace(f"Sayfa{i}/{n}", "").replace(title, "").replace(today, "").replace(credit, "")
        q = q.replace(title, "").replace(today, "").replace(credit, "")
        # the body is the same: the unmarked page differs only by its bare number
        assert any(q[k:k + len(str(i))] == str(i) and q[:k] + q[k + len(str(i)):] == m for k in range(len(q))), i


def test_long_project_name_is_elided_in_the_header(example, tmp_path):
    p, fits, opt = example
    p.name = "Uzun ad " * 60
    html, images = report.build_report(p, fits, opt)
    first = _page_texts(report.save_report(html, images, tmp_path / "l.pdf"))[0]
    assert "…" in first and "Sayfa 1 / " in first
