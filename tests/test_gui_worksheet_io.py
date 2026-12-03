"""Worksheet data the GUI must not change or drop silently (QA cycle 1, defects 2-5):

* a text in a response cell is left out of the fit like the CLI cannot do, so the GUI names
  every such cell (response and row) in ``model_warnings``; the fitted numbers equal the CLI's
  on the same data without that cell;
* CSV and XLSX export -> import keeps qualitative levels and experiment names exactly
  ('01', '1,5', '1.50', '1e3', '001'), maps an Excel number back to its level, and keeps the
  formula guard;
* an empty factor cell (quantitative or qualitative) and an unknown level are Turkish import
  errors naming the row and the value."""

import json

import pytest

from doe.cli import main as cli_main
from doe_gui import engine, tabular
from doe_gui.project import Project, ProjectError

LEVELS = ["01", "1,5", "1.50", "1e3", "=SUM(A1)"]


def _project(levels=LEVELS):
    p = Project()
    p.factors = [{"name": "A", "kind": "continuous", "low": 0, "high": 10},
                 {"name": "Q", "kind": "categorical", "levels": list(levels)}]
    p.responses = [{"name": "Y"}]
    p.worksheet = [{"run_order": i, "std_order": i, "run_type": "x", "exp_name": f"00{i}", "include": True,
                    "A": float(i % 4), "Q": levels[i % len(levels)], "Y": float(i * i % 7)} for i in range(1, 13)]
    return p


@pytest.mark.parametrize("suffix", [".csv", ".xlsx"])
def test_text_columns_round_trip_exactly(tmp_path, suffix):
    p = _project()
    path = tmp_path / f"ws{suffix}"
    (tabular.export_csv if suffix == ".csv" else tabular.export_xlsx)(p, path)
    q = Project.from_dict(p.to_dict())
    q.worksheet = []
    assert tabular.import_table(q, tabular.read_table(path)) == 12
    assert [r["Q"] for r in q.worksheet] == [r["Q"] for r in p.worksheet]
    assert [r["exp_name"] for r in q.worksheet] == [f"00{i}" for i in range(1, 13)]
    assert [r["A"] for r in q.worksheet] == [r["A"] for r in p.worksheet]
    engine.fit_all(q)     # every level is a defined level again


def test_formula_guard_still_neutralises_text_cells(tmp_path):
    p = _project()
    tabular.export_csv(p, tmp_path / "ws.csv")
    text = (tmp_path / "ws.csv").read_text(encoding="utf-8-sig")
    assert "\"'=SUM(A1)\"" in text and "\"=SUM(A1)\"" not in text


def test_excel_number_maps_back_to_its_level(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    for row in (["A", "Q", "Y", "exp_name"], [1, 1, 2.0, 7], [2, 1.5, 3.0, "x"], [3, "1e3", 4.0, None]):
        ws.append(row)
    wb.save(tmp_path / "t.xlsx")
    p = _project(["01", "1,5", "1e3"])
    tabular.import_table(p, tabular.read_table(tmp_path / "t.xlsx"))
    assert [r["Q"] for r in p.worksheet] == ["01", "1,5", "1e3"]
    assert [r["exp_name"] for r in p.worksheet] == ["7", "x", "N3"]


@pytest.mark.parametrize("suffix", [".csv", ".xlsx"])
def test_empty_factor_cell_is_a_turkish_error_naming_the_row(tmp_path, suffix):
    rows = [["A", "Q", "Y"], [1, "01", 1], [None, "01", 2]]
    path = tmp_path / f"b{suffix}"
    if suffix == ".xlsx":
        from openpyxl import Workbook

        wb = Workbook()
        for r in rows:
            wb.active.append(r)
        wb.save(path)
    else:
        path.write_text("\n".join(",".join("" if v is None else str(v) for v in r) for r in rows), encoding="utf-8")
    with pytest.raises(ProjectError) as e:
        tabular.import_table(_project(), tabular.read_table(path))
    msg = str(e.value)
    assert msg.startswith("Satır 2: 'A' faktörünün hücresi boş") and "None" not in msg and "''" not in msg


@pytest.mark.parametrize("suffix", [".csv", ".xlsx"])
@pytest.mark.parametrize("blank", [None, "   "])
def test_empty_qualitative_cell_is_a_turkish_error_naming_the_row(tmp_path, suffix, blank):
    """An empty qualitative cell used to be imported as None (a run without a level, which then
    failed only at the fit). It is refused like an empty quantitative cell, and nothing is half
    imported."""
    rows = [["A", "Q", "Y"], [1, "01", 1], [2, "1,5", 2], [3, blank, 3]]
    path = tmp_path / f"q{suffix}"
    if suffix == ".xlsx":
        from openpyxl import Workbook

        wb = Workbook()
        for r in rows:
            wb.active.append(r)
        wb.save(path)
    else:
        path.write_text("\n".join(";".join("" if v is None else str(v) for v in r) for r in rows), encoding="utf-8")
    p = _project(["01", "1,5"])
    before = list(p.worksheet)
    with pytest.raises(ProjectError) as e:
        tabular.import_table(p, tabular.read_table(path))
    msg = str(e.value)
    assert msg.startswith("Satır 3: 'Q' nitel faktörünün hücresi boş") and msg.endswith("01, 1,5.")
    assert "None" not in msg and p.worksheet == before


def test_unknown_level_is_rejected_at_import_with_row_and_value(tmp_path):
    (tmp_path / "t.csv").write_text("A,Q,Y\n1,01,1\n2,02,2\n", encoding="utf-8")
    p = _project(["01", "03"])
    before = list(p.worksheet)
    with pytest.raises(ProjectError, match=r"Satır 2: 'Q' değeri \('02'\) bu nitel faktörün seviyelerinden biri "
                                           r"değil: 01, 03"):
        tabular.import_table(p, tabular.read_table(tmp_path / "t.csv"))
    assert p.worksheet == before      # nothing half-imported


def test_ambiguous_number_is_not_guessed(tmp_path):
    """'1' and '01' are both the number 1: an Excel cell holding 1 matches the text '1' only."""
    p = _project(["1", "01"])
    (tmp_path / "t.csv").write_text("A,Q,Y\n1,1,1\n2,01,2\n", encoding="utf-8")
    tabular.import_table(p, tabular.read_table(tmp_path / "t.csv"))
    assert [r["Q"] for r in p.worksheet] == ["1", "01"]
    (tmp_path / "u.csv").write_text("A,Q,Y\n1,1.0,1\n", encoding="utf-8")
    with pytest.raises(ProjectError, match="seviyelerinden biri değil"):
        tabular.import_table(p, tabular.read_table(tmp_path / "u.csv"))


def _text_response_project():
    p = Project()
    p.factors = [{"name": "A", "kind": "continuous", "low": 0, "high": 10}]
    p.responses = [{"name": "Y"}, {"name": "Z"}]
    p.worksheet = [{"run_order": i, "std_order": i, "run_type": "x", "exp_name": f"N{i}", "include": True,
                    "A": float(i), "Y": float(2 * i + 1) + 0.1 * (i % 3), "Z": float(i)} for i in range(1, 8)]
    p.worksheet[2]["Y"] = "12.3 (tekrar)"
    p.worksheet[4]["Y"] = "?"
    p.worksheet[5]["include"] = False
    p.worksheet[5]["Z"] = "excluded rows do not count"
    p.fit["model"] = "linear"
    return Project.from_dict(p.to_dict())


def test_text_in_a_response_cell_is_named_in_the_warnings():
    p = _text_response_project()
    fits = engine.fit_all(p)
    assert fits["Y"].model.summary["n"] == 4          # 6 included rows, 2 text cells
    assert engine.text_cells(p) == {"Y": [(3, "12.3 (tekrar)"), (5, "?")]}
    w = engine.model_warnings(p, fits)[0]
    assert w.startswith("Y: 2 hücre sayı değil ve modele katılmadı (satır 3: '12.3 (tekrar)'; satır 5: '?')")


def test_text_cell_fit_equals_the_cli_without_that_cell(tmp_path, capsys):
    """GUI == CLI for the fitted numbers: the CLI refuses the text, so it gets the same data with
    those cells empty (what the GUI fitted) and must give the same model."""
    p = _text_response_project()
    fits = engine.fit_all(p)
    q = Project.from_dict(p.to_dict())
    for r in q.worksheet:
        if isinstance(r["Y"], str):
            r["Y"] = None
    q.worksheet = [r for r in q.worksheet if r["include"]]
    tabular.export_csv(q, tmp_path / "d.csv")
    cfg = {"factors": [{"name": "A", "low": 0, "high": 10}], "responses": ["Y", "Z"], "model": "linear"}
    (tmp_path / "c.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert cli_main(["fit", "--config", str(tmp_path / "c.json"), "--data", str(tmp_path / "d.csv"),
                     "--out", str(tmp_path / "m.json")]) == 0
    cli = json.loads((tmp_path / "m.json").read_text(encoding="utf-8"))
    for resp in ("Y", "Z"):
        assert fits[resp].model.coef.tolist() == pytest.approx(cli["responses"][resp]["coef"], abs=1e-12)
        assert fits[resp].model.summary["Q2"] == pytest.approx(cli["responses"][resp]["summary"]["Q2"], abs=1e-12)
