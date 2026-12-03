"""Render the visual-acceptance screenshots offscreen (main window 1400x900, wizard 1280x780).

Usage: python packaging/screenshots.py [out_dir]   (default packaging/screenshots)

1  start screen (new install: empty recent list)          -> 01_baslangic.png
2  design wizard, step 1 Amaç (Optimizasyon (RSM))         -> 02_sihirbaz_1_amac.png
3  design wizard, step 2 Yanıtlar                          -> 03_sihirbaz_2_yanitlar.png
4  design wizard, step 3 Faktörler                         -> 04_sihirbaz_3_faktorler.png
5  design wizard, step 4 Tasarım seç (CCF recommended)     -> 05_sihirbaz_4_tasarim_sec.png
6  design wizard, step 5 Özet                              -> 06_sihirbaz_5_ozet.png
7  worksheet after Bitir, measurements filled, two runs
   marked Hariç (grey)                                     -> 07_calisma_tablosu.png
8  Analiz window after fitting                             -> 08_analiz.png
9  Optimizasyon window after optimising                    -> 09_optimizasyon.png
10 Optimizasyon, Sweet spot tab (stricter goals), page
   scrolled down to the chart                              -> 10_sweet_spot.png
11 report PDF, first page with its header (1.6; QtPdf)    -> 11_rapor.png
15 Analiz, 'Modeli düzenle' term checklist (Yield)         -> 15_modeli_duzenle.png
17 worksheet with a derived "= name" column, one cell
   excluded for its response only (Ctrl+H, 1.6)            -> 17_turetilmis_yanit.png
18 Faktörler: a qualitative factor with 3 levels (1.5)      -> 18_nitel_faktorler.png
19 worksheet with the 3 level names                        -> 19_nitel_calisma_tablosu.png
20 Analiz, Katsayı tablosu: one row per level, the
   reference row with SE/CI/p (1.6)                        -> 20_nitel_katsayilar.png
21 Faktörler: a linear constraint (1.5)                    -> 21_kisitlar.png
22 wizard step 4 with the constraint                       -> 22_kisit_tasarim_sec.png
23 Optimizasyon contour, infeasible region hatched (1.6)   -> 23_kisit_optimizasyon.png
24 report PDF, the constraints section                    -> 24_kisit_rapor.png
25 a long Monte Carlo run: progress bar and İptal (1.6)    -> 25_ilerleme_iptal.png

There is one theme since 1.7; 12-14 (the dark/light theme variants) and 16 (an import summary)
are gone, the other numbers are kept.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FACTORS = (("Temperature", "°C", "40 – 80"), ("Time", "dk", "10 – 50"), ("Catalyst", "g", "1 – 3"))
RESPONSES = (("Yield", "Verim", "%", "maximize", ("70", "90", "")), ("Impurity", "Safs", "%", "minimize",
                                                                       ("", "0,5", "2")))


def render_pdf_page(pdf: Path, png: Path, width: int = 1400, height: int = 900, scale: float = 1.25,
                    find: str | None = None) -> None:
    """First page of ``pdf`` (or the page holding the text ``find``, from a little above it) at
    ``scale`` x 96 dpi, top part, centred on a grey canvas."""
    from PySide6.QtCore import QSize, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QPainter
    from PySide6.QtPdf import QPdfDocument

    doc = QPdfDocument()
    doc.load(str(pdf))
    index, top = 0, 0
    if find:
        for i in range(doc.pageCount()):
            text = doc.getAllText(i).text()
            if find in text:
                sel = doc.getSelectionAtIndex(i, text.index(find), len(find))
                index, top = i, max(0, int(sel.boundingRectangle().top() / 72 * 96 * scale) - 40)
                break
        else:
            raise RuntimeError(f"{find!r} is not in {pdf}")
    pts = doc.pagePointSize(index)
    w, h = int(pts.width() / 72 * 96 * scale), int(pts.height() / 72 * 96 * scale)
    page = doc.render(index, QSize(w, h))
    top = min(top, max(0, h - (height - 20)))
    canvas = QImage(width, height, QImage.Format_RGB32)
    canvas.fill(QColor("#5f6b78"))
    p = QPainter(canvas)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    x = (width - w) // 2
    p.fillRect(x + 6, 26, w, height, QColor("#3d4650"))  # shadow
    p.fillRect(x, 20, w, height, QColor("white"))  # rendered pages are transparent
    p.drawImage(x, 20, page.copy(0, top, w, height - 20))
    p.setPen(Qt.white)
    # QPainter on a QImage does not get the widget stylesheet font: name the app's font
    font = QFont()
    font.setFamilies(["Segoe UI", "DejaVu Sans"])
    font.setPointSize(11)
    p.setFont(font)
    p.drawText(16, 40, f"Rapor (PDF), sayfa {index + 1} / {doc.pageCount()}")
    p.end()
    canvas.save(str(png))


def main(argv: list[str]) -> int:
    from PySide6.QtCore import QSettings

    from doe_gui import engine
    from doe_gui.app import make_app
    from doe_gui.mainwindow import ANALYSIS, FACTORS as FACTORS_PAGE, OPTIMIZE, START, WORKSHEET, MainWindow
    from doe_gui.pages.analysis_page import AnalysisPage
    from doe_gui.pages.factors_page import FactorsPage
    from doe_gui.pages.optimize_page import OptimizePage
    from doe_gui.pages.worksheet_page import WorksheetPage

    out = Path(argv[0]) if argv else ROOT / "packaging" / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    app = make_app()

    def settle() -> None:
        for _ in range(12):  # layouts with wrapped text settle over several passes
            app.processEvents()

    def save(widget, name: str) -> None:
        settle()
        img = widget.grab()
        img.save(str(out / name))
        print(f"{out / name}  {img.width()}x{img.height()}")

    def type_in(grid, row: int, col: int, text: str) -> None:
        grid.table.item(row, col).setText(text)
        settle()

    with tempfile.TemporaryDirectory() as tmp:
        win = MainWindow(settings=QSettings(str(Path(tmp) / "s.ini"), QSettings.IniFormat), interactive=False)
        win.resize(1400, 900)
        win.show()
        win.go_to(START)
        save(win, "01_baslangic.png")

        # the wizard, as a user fills it in: the example's chemistry
        wiz = win.new_design()
        wiz.resize(1280, 780)
        wiz.tiles["rsm"].click()
        save(wiz, "02_sihirbaz_1_amac.png")
        wiz.next()
        for name, abbr, unit, goal, bounds in RESPONSES:
            n = wiz.responses.table.rowCount() - 1
            type_in(wiz.responses, n, 0, name)
            type_in(wiz.responses, n, 1, abbr)
            type_in(wiz.responses, n, 2, unit)
            combo = wiz.responses.table.cellWidget(n, 4)
            combo.setCurrentIndex(combo.findData(goal))
            settle()
            for j, text in enumerate(bounds, 5):
                if text:
                    type_in(wiz.responses, n, j, text)
        save(wiz, "03_sihirbaz_2_yanitlar.png")
        wiz.next()
        for name, unit, settings in FACTORS:
            n = wiz.factors.table.rowCount() - 1
            type_in(wiz.factors, n, 0, name)
            type_in(wiz.factors, n, 2, unit)
            type_in(wiz.factors, n, 4, settings)
        save(wiz, "04_sihirbaz_3_faktorler.png")
        wiz.next()
        assert win.tasks.wait(120), "candidates timed out"
        save(wiz, "05_sihirbaz_4_tasarim_sec.png")
        wiz.next()
        save(wiz, "06_sihirbaz_5_ozet.png")
        assert wiz.finish() and win.tasks.wait(120), win.messages

        # measurements: the example's simulated laboratory; two runs marked Hariç
        win.project.example = True
        engine.simulate_example_responses(win.project)
        win.project.example = False
        ws = win.page(WorksheetPage)
        win.refresh_all()
        ws.set_included(4, False)
        ws.set_included(11, False)
        win.go_to(WORKSHEET)
        save(win, "07_calisma_tablosu.png")

        win.go_to(ANALYSIS)
        win.page(AnalysisPage).run_fit()
        assert win.tasks.wait(300), "fit timed out"
        save(win, "08_analiz.png")
        win.go_to(OPTIMIZE)
        page = win.page(OptimizePage)
        page.run_optimize()
        assert win.tasks.wait(300), "optimisation timed out"
        save(win, "09_optimizasyon.png")
        # stricter acceptance limits (Yield >= 78 %, Impurity <= 1 %) so the map shows all three regions
        page.goal_table.item(0, 2).setText("78")
        page.goal_table.item(1, 4).setText("1")
        page.run_optimize()
        assert win.tasks.wait(300), "optimisation timed out"
        page.c_x.setCurrentText("Time")
        page.c_y.setCurrentText("Catalyst")
        page.plot_tabs.setCurrentIndex(1)
        # the chart keeps a 380 px canvas (QA3 D6); at 1400x900 the page scrolls down to it
        settle()
        bar = page.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        save(win, "10_sweet_spot.png")
        bar.setValue(0)

        pdf = Path(tmp) / "rapor.pdf"
        assert win.export_report(pdf) and win.tasks.wait(300) and win.last_report == pdf, win.messages
        render_pdf_page(pdf, out / "11_rapor.png")
        print(out / "11_rapor.png")

        # the per-response model editor: Yield reduced by hand (shown, not applied)
        win.go_to(ANALYSIS)
        ed = win.page(AnalysisPage).open_model_editor("Yield")
        for term in ("Time*Catalyst", "Catalyst^2"):
            ed.set_term(term, False)
        save(ed, "15_modeli_duzenle.png")
        ed.reject()

        # 1.6: a derived response is a live "= name" column; one measured cell is excluded for its
        # response only (Ctrl+H)
        win.dirty = False
        p = engine.example_project()
        p.responses.append({"name": "Oran", "abbr": "Or", "unit": "", "formula": "[Yield] / [Impurity]",
                            "derived": True})
        p.recompute_derived()
        win.set_project(p, None)
        win.go_to(WORKSHEET)
        ws = win.page(WorksheetPage)
        ws.table.setCurrentCell(2, ws.columns.index("Yield"))
        assert ws.toggle_excluded_for(), win.messages
        save(win, "17_turetilmis_yanit.png")
        win.dirty = False

        # 1.5: a qualitative factor with three levels, entered as text in the Faktörler grid
        win.dirty = False
        win.new_project()
        win.project.name = "Çözücü taraması"
        win.go_to(FACTORS_PAGE)
        grid = win.page(FactorsPage).grid
        for name, unit, kind, settings in (("Çözücü", "", "categorical", "Su, Etanol, Aseton"),
                                           ("Sıcaklık", "°C", "continuous", "20 – 60")):
            n = grid.table.rowCount() - 1
            type_in(grid, n, 0, name)
            type_in(grid, n, 2, unit)
            if kind == "categorical":
                combo = grid.table.cellWidget(n, 3)
                combo.setCurrentIndex(combo.findData(kind))
                settle()
            type_in(grid, n, 4, settings)
        save(win, "18_nitel_faktorler.png")
        p = win.project
        p.responses = [{"name": "Verim", "abbr": "Verim", "unit": "%"}]
        p.design.update({"type": "full_factorial", "model": "interaction", "center_points": 3, "seed": 1})
        engine.apply_design(p, engine.generate_design(p))
        effect = {"Su": 62.0, "Etanol": 78.0, "Aseton": 70.0}
        for i, row in enumerate(p.worksheet):
            t = (float(row["Sıcaklık"]) - 40) / 20
            row["Verim"] = round(effect[row["Çözücü"]] + 3.0 * t + 0.4 * ((i * 7) % 5 - 2), 1)
        p.fit["model"] = "interaction"
        win.refresh_all()
        win.go_to(WORKSHEET)
        save(win, "19_nitel_calisma_tablosu.png")
        win.go_to(ANALYSIS)
        ap = win.page(AnalysisPage)
        ap.run_fit()
        assert win.tasks.wait(300), "fit timed out"
        ap.tabs.setCurrentIndex(3)  # Katsayı tablosu
        save(win, "20_nitel_katsayilar.png")

        # 1.5: a linear constraint on the experimental region, Temperature + Time <= 100, typed into
        # the Faktörler window (Tasarım → Deney bölgesi kısıtı ekle shows the table)
        win.dirty = False
        win.new_project()
        win.project.name = "Kısıtlı bölge"
        win.go_to(FACTORS_PAGE)
        grid = win.page(FactorsPage).grid
        for name, unit, settings in FACTORS:
            n = grid.table.rowCount() - 1
            type_in(grid, n, 0, name)
            type_in(grid, n, 2, unit)
            type_in(grid, n, 4, settings)
        assert win.add_constraint(), win.messages
        cg = win.page(FactorsPage).constraints
        type_in(cg, 0, 0, "1")
        type_in(cg, 0, 1, "1")
        type_in(cg, 0, 4, "100")
        save(win, "21_kisitlar.png")
        p = win.project
        p.responses = [{"name": name, "abbr": abbr, "unit": unit} for name, abbr, unit, _, _ in RESPONSES]
        p.goals = {"Yield": {"goal": "maximize", "low": 70, "target": 90, "high": None, "weight": 1,
                             "critical": False},
                   "Impurity": {"goal": "minimize", "low": None, "target": 0.5, "high": 2, "weight": 1,
                                "critical": False}}
        p.design["objective"] = "rsm"
        wiz = win.open_wizard()
        wiz.resize(1280, 780)
        wiz.go_step(3)
        assert win.tasks.wait(120), "candidates timed out"
        save(wiz, "22_kisit_tasarim_sec.png")
        assert wiz.finish() and win.tasks.wait(120), win.messages
        win.project.example = True
        engine.simulate_example_responses(win.project)
        win.project.example = False
        win.refresh_all()
        win.go_to(ANALYSIS)
        win.page(AnalysisPage).run_fit()
        assert win.tasks.wait(300), "fit timed out"
        win.go_to(OPTIMIZE)
        page = win.page(OptimizePage)
        page.run_optimize()
        assert win.tasks.wait(300), "optimisation timed out"
        page.c_x.setCurrentText("Temperature")
        page.c_y.setCurrentText("Time")
        page.plot_tabs.setCurrentIndex(0)
        save(win, "23_kisit_optimizasyon.png")
        pdf = Path(tmp) / "kisit_rapor.pdf"
        assert win.export_report(pdf) and win.tasks.wait(300) and win.last_report == pdf, win.messages
        render_pdf_page(pdf, out / "24_kisit_rapor.png", find="Kısıtlar (deney bölgesi)")
        print(out / "24_kisit_rapor.png")

        # 1.6: a long run shows its progress and İptal (Esc) in the status bar; cancelling leaves
        # the project as it was
        mc = win.project.optimizer["monte_carlo"]
        mc["n"] = 1_000_000
        page.run_optimize()
        deadline = time.monotonic() + 120
        while not (win.progress.maximum() > 0 and win.progress.value() >= 450) and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.01)
        assert win.tasks.busy, "the Monte Carlo run ended before the screenshot"
        save(win, "25_ilerleme_iptal.png")
        win.cancel_job()
        deadline = time.monotonic() + 300
        while (win.tasks.busy or win.tasks.stopping) and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        mc["n"] = 10000
        if win.messages:
            print("messages:", win.messages)
        win.dirty = False
        win.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
