"""Worksheet import robustness (QA cycle 2, defects D1, D4, D5).

* D1: a ``run_order``/``std_order`` cell that is not a whole number >= 1 is a Turkish import
  error naming the row; before, the text reached the project, 'Modeli uydur' raised an uncaught
  ProjectError and a project saved with it did not open again.
* D4: a CSV saved by Turkish Excel (Windows-1254, ';') imports with its Turkish characters; a
  file in no known encoding is a Turkish message, never Python's codec text.
* D5: a damaged or mis-named .xlsx is a Turkish message, never 'BadZipFile'."""

import csv
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from doe_gui import engine, tabular  # noqa: E402
from doe_gui.project import Project, ProjectError  # noqa: E402


def _project():
    p = engine.example_project()
    engine.simulate_example_responses(p)
    return p


def _rows(path):
    return list(csv.reader(open(path, encoding="utf-8-sig")))


def _write(path, rows, encoding="utf-8", delimiter=","):
    with open(path, "w", newline="", encoding=encoding) as fh:
        csv.writer(fh, delimiter=delimiter).writerows(rows)


@pytest.mark.parametrize("col,value", [("run_order", "x1"), ("std_order", "A1"), ("run_order", "1.5"),
                                       ("std_order", "0"), ("run_order", "-3"), ("std_order", "1e12")])
def test_bad_run_column_is_rejected_with_row(tmp_path, col, value):
    p = _project()
    path = tmp_path / "a.csv"
    tabular.export_csv(p, path)
    rows = _rows(path)
    rows[3][rows[0].index(col)] = value
    _write(path, rows)
    before = [dict(r) for r in p.worksheet]
    with pytest.raises(ProjectError) as e:
        tabular.import_table(p, tabular.read_table(path))
    assert str(e.value).startswith("Satır 3: ") and col in str(e.value) and "tam sayı" in str(e.value)
    assert p.worksheet == before   # nothing reached the project


def test_run_columns_import_as_ints_and_project_reopens(tmp_path):
    p = _project()
    path = tmp_path / "a.csv"
    tabular.export_csv(p, path)
    rows = _rows(path)
    rows[1][rows[0].index("run_order")] = ""     # empty keeps the row number
    rows[2][rows[0].index("run_type")] = "7"     # a number in run_type stays text
    _write(path, rows)
    q = Project.from_dict(p.to_dict())
    tabular.import_table(q, tabular.read_table(path))
    assert all(isinstance(r["run_order"], int) and isinstance(r["std_order"], int) for r in q.worksheet)
    assert q.worksheet[0]["run_order"] == 1 and q.worksheet[1]["run_type"] == "7"
    q.save(tmp_path / "p.doeproj")
    assert Project.load(tmp_path / "p.doeproj").worksheet == q.worksheet
    engine.fit_all(q)


def test_turkish_excel_cp1254_semicolon_csv(tmp_path):
    p = _project()
    path = tmp_path / "a.csv"
    tabular.export_csv(p, path)
    text = path.read_text(encoding="utf-8-sig").replace('"N1"', '"Deney ığüşİĞ"')
    path.write_bytes(text.replace(",", ";").encode("cp1254"))
    q = Project.from_dict(p.to_dict())
    assert tabular.import_table(q, tabular.read_table(path)) == len(p.worksheet)
    assert [r["exp_name"] for r in q.worksheet] == [
        "Deney ığüşİĞ" if r["exp_name"] == "N1" else r["exp_name"] for r in p.worksheet]
    assert [r["Yield"] for r in q.worksheet] == [r["Yield"] for r in p.worksheet]


def test_utf16_and_sep_line_and_decimal_comma(tmp_path):
    p = _project()
    names = p.factor_names
    path = tmp_path / "u.csv"
    lines = ["sep=;", ";".join(names), "60;30,5;2", "40;10;1"]
    path.write_bytes("\r\n".join(lines).encode("utf-16"))
    q = Project.from_dict(p.to_dict())
    assert tabular.import_table(q, tabular.read_table(path)) == 2
    assert q.worksheet[0][names[1]] == 30.5


def test_delimiter_detection():
    assert tabular.csv_delimiter('"a";"b, c";"d"') == ";"
    assert tabular.csv_delimiter("a\tb\tc") == "\t"
    assert tabular.csv_delimiter("a,b,c") == ","
    assert tabular.csv_delimiter("Sıcaklık, °C;Süre", "20,5;3,5") == ";"


def test_undecodable_csv_is_turkish(tmp_path):
    path = tmp_path / "b.csv"
    path.write_bytes(b"A,B\n\x81\x8d\x8f,\x90\x9d\n")   # undefined in cp1254 and cp1252
    with pytest.raises(ProjectError) as e:
        tabular.read_table(path)
    assert "karakter kodlaması" in str(e.value) and "codec" not in str(e.value)


@pytest.mark.parametrize("content", [b"a,b\n1,2\n", b"PK\x03\x04broken", b""])
def test_damaged_xlsx_is_turkish(tmp_path, content):
    path = tmp_path / "tablo.xlsx"
    path.write_bytes(content)
    with pytest.raises(ProjectError) as e:
        tabular.read_table(path)
    msg = str(e.value)
    assert "Excel dosyası açılamadı" in msg and "zip" not in msg.lower() and "BadZip" not in msg


def test_old_xls_is_named(tmp_path):
    path = tmp_path / "eski.xls"
    path.write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(ProjectError, match=r"\.xls\) desteklenmiyor"):
        tabular.read_table(path)


def test_gui_import_and_fit_do_not_crash(tmp_path):
    """The GUI path of the D1 repro: the import is refused with a Turkish box, the fit runs."""
    from PySide6.QtCore import QSettings

    from gui_support import dispose
    from doe_gui.app import make_app
    from doe_gui.mainwindow import MainWindow
    from doe_gui.pages.analysis_page import AnalysisPage
    from doe_gui.pages.worksheet_page import WorksheetPage

    make_app()
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    try:
        w.project = _project()
        w.refresh_all()
        path = tmp_path / "a.csv"
        tabular.export_csv(w.project, path)
        rows = _rows(path)
        rows[1][rows[0].index("run_order")] = "x1"
        _write(path, rows)
        w.page(WorksheetPage).import_file(str(path))
        assert w.messages[-1][0] == "İçe aktarma başarısız" and "Satır 1" in w.messages[-1][1]
        w.go_to(4)
        w.page(AnalysisPage).run_fit()
        w.tasks.wait(120)
        assert w.fits
        w.save_to(str(tmp_path / "p.doeproj"))
        Project.load(tmp_path / "p.doeproj")
    finally:
        dispose(w)
