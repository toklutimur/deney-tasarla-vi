"""Untrusted project data: no rich text from design diagnostics, no formula injection on export."""

import csv
import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")
openpyxl = pytest.importorskip("openpyxl")

from PySide6.QtCore import QSettings, Qt  # noqa: E402

from doe_gui import engine, tabular  # noqa: E402
from gui_support import dispose  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.project import Project, ProjectError  # noqa: E402

EVIL = "<img src=x>"
FORMULAS = ["=HYPERLINK(\"http://x\",\"a\")", "+1+cmd|' /C calc'!A0", "-2+3", "@SUM(A1)", "\tx", "\rx"]
CR, LF = chr(13), chr(10)


@pytest.fixture(scope="module")
def app():
    return make_app()


@pytest.fixture
def win(app, tmp_path):
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    yield w
    dispose(w)


@pytest.mark.parametrize("key", ["d_efficiency", "condition_number", "singular"])
def test_non_numeric_design_diagnostics_are_rejected_on_load(key):
    d = engine.example_project().to_dict()
    d["design_result"]["diagnostics"][key] = EVIL
    with pytest.raises(ProjectError, match="Proje dosyası bozuk") as e:
        Project.from_dict(d)
    assert "sayı olmalı" in str(e.value)


def test_non_numeric_resolution_is_rejected_but_info_text_is_kept():
    d = engine.example_project().to_dict()
    d["design_result"]["info"]["generators"] = ["E=ABCD"]  # real info text: still loads
    assert Project.from_dict(d).design_result["info"]["generators"] == ["E=ABCD"]
    d["design_result"]["info"]["resolution"] = EVIL
    with pytest.raises(ProjectError, match="resolution"):
        Project.from_dict(d)


def test_wizard_and_worksheet_show_project_text_literally(win, app):
    """Names typed in the wizard grids, a file's exp names and engine texts never render as HTML."""
    from PySide6.QtWidgets import QLabel

    assert win.open_example()
    win.project.worksheet[0]["exp_name"] = EVIL
    win.go_to(3)
    ws = win.pages[3]
    row = next(i for i, r in enumerate(ws.rows) if r["exp_name"] == EVIL)
    assert ws.table.item(row, ws.columns.index("exp_name")).text() == EVIL
    assert ws.info.textFormat() == Qt.PlainText and ws.design_warning.textFormat() == Qt.PlainText
    wiz = win.open_wizard()
    try:
        wiz.next()
        wiz.responses.table.item(0, 0).setText(EVIL)
        app.processEvents()
        app.processEvents()
        assert wiz.project.response_names[0] == EVIL
        assert wiz.responses.table.item(0, 0).text() == EVIL
        wiz.next()
        wiz.factors.table.item(0, 0).setText(EVIL)  # the response's name: refused, quoted plainly
        app.processEvents()
        assert wiz.project.factor_names[0] != EVIL and EVIL in win.messages[-1][1]
        wiz.factors.table.item(0, 0).setText(EVIL + " 2")
        app.processEvents()
        app.processEvents()
        wiz.factors.table.item(0, 4).setText("60 – 20")  # invalid range: the error label quotes the name
        app.processEvents()
        app.processEvents()
        assert EVIL in wiz.factors.errors.text()
        assert not wiz.next() and EVIL in win.messages[-1][1]  # message boxes are plain text
        for lab in wiz.findChildren(QLabel):
            if EVIL in lab.text():
                assert lab.textFormat() == Qt.PlainText, lab.objectName()
        for lab in (wiz.objective_info, wiz.design_info, wiz.data_warning, wiz.factors.errors, wiz.factors.count,
                    *wiz.summary_labels.values()):
            assert lab.textFormat() == Qt.PlainText
        from PySide6.QtWidgets import QMessageBox

        assert win._box(QMessageBox.Warning, "t", EVIL).textFormat() == Qt.PlainText
    finally:
        wiz.close()


def _evil_project():
    p = engine.example_project()
    # the worksheet holds only defined levels (import rejects any other value)
    p.factors.append({"name": "=Kat", "unit": "", "kind": "categorical", "levels": list(FORMULAS)})
    for i, r in enumerate(p.worksheet):
        r["=Kat"] = FORMULAS[i % len(FORMULAS)]
        r["Yield"] = -1.5 if i == 0 else r["Yield"]  # negative number must stay a number
    return p


def test_csv_export_neutralises_formulas(tmp_path):
    p = _evil_project()
    path = tmp_path / "t.csv"
    tabular.export_csv(p, path)
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    head = rows[0]
    assert "'=Kat" in head and "=Kat" not in head
    col = head.index("'=Kat")
    for r in rows[1:]:
        assert r[col] in [tabular._csv_value(f) for f in FORMULAS]
        assert "\r" not in r[col] and "\n" not in r[col]
    y = head.index("Yield")
    assert rows[1][y] == "-1.5"  # a number, not "'-1.5"
    for r in rows[1:]:
        for cell in r:
            assert not cell.startswith(tabular.FORMULA_START) or cell == rows[1][y] or _is_number(cell)
    # round trip: import strips the guard again
    q = Project.from_dict(p.to_dict())
    tabular.import_table(q, tabular.read_table(path))
    _same_text(q, p)
    assert q.worksheet[0]["Yield"] == -1.5


INNER = ["a;=1+1", " =1+1", "x\t=1", "b, @SUM(A1)", "a\n=1+1", "a\r=1+1"]


@pytest.mark.parametrize("delimiter", [",", ";", "\t"])
def test_csv_has_no_formula_cell_under_any_separator(tmp_path, delimiter):
    """A spreadsheet may split the file on another delimiter than ',' (Turkish Excel: ';').
    Whatever it splits on, no resulting cell may start with a trigger, even after spaces."""
    p = _evil_project()
    for i, r in enumerate(p.worksheet):
        r["=Kat"] = INNER[i % len(INNER)]
    # levels as they come back (a line break inside a cell is written as a space)
    p.factors[-1]["levels"] = list(dict.fromkeys(" ".join(v.splitlines()).strip() for v in INNER))
    path = tmp_path / "t.csv"
    tabular.export_csv(p, path)
    text = path.read_text(encoding="utf-8-sig")
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh, delimiter=delimiter))
    for r in rows:
        for cell in r:
            c = cell.strip().strip('"').strip()
            assert not c.startswith(("=", "+", "@")) and not (c.startswith("-") and not _is_number(c)), (cell, text)
    # every text field is quoted
    assert '"factorial"' in text or '"centre"' in text
    for value in INNER:
        assert f'"{tabular._csv_value(value)}"' in text
    q = Project.from_dict(p.to_dict())
    tabular.import_table(q, tabular.read_table(path))
    assert [r["=Kat"] for r in q.worksheet] == [" ".join(r["=Kat"].splitlines()).strip() for r in p.worksheet]


def _same_text(q, p):
    """Round trip of the neutralised cells. Import trims surrounding whitespace by design, so
    the tab/CR cases only have to come back without their guard apostrophe."""
    for got, want in zip((r["=Kat"] for r in q.worksheet), (r["=Kat"] for r in p.worksheet)):
        assert got == (want.strip() if want[0] in (CR, "\t") else want)


def _is_number(s):
    try:
        float(s)
        return True
    except ValueError:
        return False


def test_xlsx_export_stores_formula_text_as_strings(tmp_path):
    p = _evil_project()
    path = tmp_path / "t.xlsx"
    tabular.export_xlsx(p, path)
    ws = openpyxl.load_workbook(path).worksheets[0]  # not data_only: a formula would show as 'f'
    head = [c.value for c in ws[1]]
    col = head.index("=Kat") + 1
    assert ws.cell(row=1, column=col).data_type == "s"
    for i in range(2, ws.max_row + 1):
        c = ws.cell(row=i, column=col)
        # XML stores a CR as a line feed: compare with that normalisation
        assert c.data_type == "s" and c.value in [f.replace(CR, LF) for f in FORMULAS] and c.quotePrefix
    y = ws.cell(row=2, column=head.index("Yield") + 1)
    assert y.data_type == "n" and y.value == -1.5
    with open(path, "rb") as fh:  # no formula element anywhere in the sheet XML
        import zipfile

        xml = zipfile.ZipFile(fh).read("xl/worksheets/sheet1.xml").decode()
    assert "<f>" not in xml
    q = Project.from_dict(json.loads(json.dumps(p.to_dict())))
    tabular.import_table(q, tabular.read_table(path))
    _same_text(q, p)


# --- 1.3 increment B: names from an untrusted project file ---------------------------------
LONG = "Ş" * 100


def _hostile_project_file(tmp_path, names: dict):
    """The example project with its names replaced (every occurrence, JSON-escaped) and saved as
    a .doeproj: a file from someone else is untrusted text. Each response gets its own model
    (main-effect terms only, so a whole-string replace renames every reference)."""
    d = engine.example_project().to_dict()
    d["fit"]["models"] = {"Yield": ["Temperature", "Time", "Catalyst"], "Impurity": ["Temperature", "Time"]}
    raw = json.dumps(d, ensure_ascii=False)
    for old, new in names.items():
        raw = raw.replace(f'"{old}"', json.dumps(new, ensure_ascii=False))
    path = tmp_path / "evil.doeproj"
    path.write_text(raw, encoding="utf-8")
    return path


def test_untrusted_names_show_literally_and_export_safely(win, app, tmp_path):
    """Names from a project file are untrusted: rich-text tags stay text, formula triggers are
    guarded on export, very long names never break a window."""
    from PySide6.QtWidgets import QLabel, QListWidget

    from doe_gui import report
    from doe_gui.mainwindow import ANALYSIS

    names = {"Temperature": "<b>Temp</b>", "Time": LONG, "Yield": "=cmd|' /C calc'!A0", "Impurity": "<img src=x>"}
    path = _hostile_project_file(tmp_path, names)
    assert win.open_project(path, ask=False), win.messages
    p = win.project
    long_cut = LONG
    assert p.factor_names == ["<b>Temp</b>", long_cut, "Catalyst"]
    assert p.response_names == ["=cmd|' /C calc'!A0", "<img src=x>"]
    # every label that shows a name is plain text, in every window that was built
    win.go_to(ANALYSIS)
    ap = win.page_by_name("AnalysisPage")
    ap.update_state()
    assert "<img src=x>" in ap.own_models.text() and ap.own_models.textFormat() == Qt.PlainText
    ed = ap.open_model_editor()
    assert [ed.responses.item(i).text() for i in range(ed.responses.count())] == p.response_names
    # terms are shown by abbreviation (QA2 D13); the real term and its tooltip keep the name, escaped
    assert "<b>Temp</b>" in [ed.terms.item(i).data(Qt.UserRole) for i in range(ed.terms.count())]
    assert any("&lt;b&gt;Temp&lt;/b&gt;" in ed.terms.item(i).toolTip() for i in range(ed.terms.count()))
    ed.terms_title.text()  # the title quotes the response name: plain text
    assert ed.terms_title.textFormat() == Qt.PlainText and ed.warn_label.textFormat() == Qt.PlainText
    for lst in ed.findChildren(QListWidget):
        assert lst.count() > 0
    ed.close()
    for page in [x for x in win.pages if x is not None]:
        for lab in page.findChildren(QLabel):
            if any(n in lab.text() for n in names.values()) or long_cut in lab.text():
                assert lab.textFormat() == Qt.PlainText, (type(page).__name__, lab.objectName())
    assert win.width() <= 1400 + 50  # a 500-character name does not widen the window
    # export: formula text is neutralised, the report escapes the tags
    tabular.export_csv(p, tmp_path / "e.csv")
    raw = (tmp_path / "e.csv").read_text(encoding="utf-8-sig")
    assert "'=cmd|' /C calc'!A0" in raw
    html, _ = report.build_report(p, None, None)
    assert "<b>Temp</b>" not in html and "&lt;b&gt;Temp&lt;/b&gt;" in html and "<img src=x>" not in html
