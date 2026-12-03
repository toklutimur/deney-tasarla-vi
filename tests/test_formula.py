"""Derived-response formulas (``doe.formula``), the CLI's ``derived`` and ``exclude`` keys, and
their GUI mirror (project format 5: ``formula`` and ``excluded_for``). Known results: formulas
evaluate to the arithmetic they spell, a per-response exclusion equals that value left empty,
GUI == CLI at atol 1e-12, renames reach the names inside formulas."""

import csv
import json

import numpy as np
import pytest

from doe import formula as fm
from doe.cli import main as cli_main
from doe_gui import engine, grids, project as project_mod, tabular
from doe_gui.project import Project, ProjectError
from doe_gui.resources import examples_dir

EX = examples_dir()


# --- doe.formula ----------------------------------------------------------------------------
def test_name_syntax_brackets_bare_words_and_arithmetic():
    f = fm.compile_formula("[Verim %] / Saflik * 100 - (2 + 1)", ["Verim %", "Saflik"])
    assert f([45.0, 90.0]) == 45.0 / 90.0 * 100 - 3
    assert fm.compile_formula("[a]]b] * 2", ["a]b"])([4.0]) == 8.0          # ']' doubled inside brackets
    assert fm.compile_formula("-[x]", ["x"])([2.0]) == -2.0
    assert fm.compile_formula("[x] / [y]", ["x", "y"])([1.0, 0.0]) is None  # division by zero: missing
    assert fm.compile_formula("[x] + 1", ["x"])([None]) is None             # missing input: missing
    assert fm.references("[A b] * c + [A b]") == ["A b", "c"]
    assert fm.canonical("Verim/Saflik*100") == "[Verim]/[Saflik]*100"


def test_rename_swaps_names_and_leaves_numbers():
    text = "[Yield] / [Purity] * 1e2 + Yield2"
    assert fm.rename_formula(text, {"Yield": "Purity", "Purity": "Yield"}) == "[Purity] / [Yield] * 1e2 + [Yield2]"
    assert fm.rename_formula("[a]+[b]", {"a": "x]y"}) == "[x]]y]+[b]"
    assert fm.compile_formula(fm.rename_formula("[a]+[b]", {"a": "x]y"}), ["x]y", "b"])([1.0, 2.0]) == 3.0


@pytest.mark.parametrize("text, code", [
    ("[x] +", "syntax"), ("log([x])", "unknown"), ("[x] ** 2", "syntax"), ("[x]; 1", "syntax"),
    ("[nope] * 2", "unknown"), ("[Q] + 1", "qualitative"), ("", "empty"), ("[x" , "syntax"),
    ("1" * (fm.MAX_FORMULA + 1), "too_long"), ("-" * (fm.MAX_DEPTH + 1) + "[x]", "too_deep"),
])
def test_bad_formulas_raise_with_a_code(text, code):
    with pytest.raises(fm.FormulaError) as e:
        fm.compile_formula(text, ["x"], ["Q"]) if code != "qualitative" else fm.compile_formula(text, ["x", "Q"], ["Q"])
    assert e.value.code == code


def test_evaluate_follows_dependencies_and_reports_cycles():
    rows = [{"a": 2.0, "b": 4.0}, {"a": None, "b": 1.0}]
    formulas = {"s": "[r] + 1", "r": "[a] / [b]", "c1": "[c2] * 2", "c2": "[c1] + 1", "self": "[self]",
                "bad": "[zz]", "uses_bad": "[bad] + 1"}
    problems = fm.evaluate(formulas, rows, lambda row, n: row.get(n), ["a", "b", *formulas])
    assert rows[0]["r"] == 0.5 and rows[0]["s"] == 1.5           # r before s although listed after
    assert rows[1]["r"] is None and rows[1]["s"] is None          # a missing input propagates as missing
    assert {n: e.code for n, e in problems.items()} == {"c1": "cycle", "c2": "cycle", "self": "cycle",
                                                        "bad": "unknown", "uses_bad": "input"}
    assert all(r[n] is None for r in rows for n in problems)       # never stale values


def test_project_copy_of_max_formula_equals_engine():
    assert project_mod.MAX_FORMULA == fm.MAX_FORMULA


# --- project format 5 -----------------------------------------------------------------------
def _ratio_project() -> Project:
    p = engine.example_project()
    p.responses.append({"name": "Ratio", "abbr": "R", "unit": "", "formula": "[Yield] / [Impurity]", "derived": True})
    p.recompute_derived()
    return p


def test_format_5_round_trip_recomputes_and_type_checks(tmp_path):
    p = _ratio_project()
    p.worksheet[3]["excluded_for"] = ["Yield"]
    assert p.worksheet[0]["Ratio"] == p.worksheet[0]["Yield"] / p.worksheet[0]["Impurity"]
    p.save(tmp_path / "p.doeproj")
    data = json.loads((tmp_path / "p.doeproj").read_text(encoding="utf-8"))
    assert data["format_version"] == 6 and data["responses"][2]["formula"] == "[Yield] / [Impurity]"
    data["worksheet"][0]["Ratio"] = 123.0                          # stale value written by hand
    q = Project.from_dict(data)
    assert q.worksheet[0]["Ratio"] == p.worksheet[0]["Ratio"] and q.worksheet[3]["excluded_for"] == ["Yield"]
    for bad, msg in (({"responses": [{"name": "R", "formula": 5}]}, r"formülü \('formula'\) metin olmalı"),
                     ({"responses": [{"name": "R", "formula": "1" * 1001}]}, "1000 karakterden uzun"),
                     ({"worksheet": [{"run_order": 1, "std_order": 1, "excluded_for": "Yield"}]}, "bir liste olmalı"),
                     ({"worksheet": [{"run_order": 1, "std_order": 1, "excluded_for": [3]}]}, "yanıt adlarından")):
        with pytest.raises(ProjectError, match="Proje dosyası bozuk: .*" + msg):
            Project.from_dict({"format": "doeproj", "format_version": 5, **bad})
    with pytest.raises(ProjectError, match="daha yeni"):
        Project.from_dict({"format": "doeproj", "format_version": 7})


def test_format_5_default_scheme_is_renamed_to_distance(monkeypatch):
    """Format 6 renamed the default desirability scheme to 'distance'. A format 1-5 file could
    hold two schemes; the old default name is recognised by its sha256 (the name is not in the
    source), so here the constant is pointed at a stand-in name. Any other unknown value is
    rejected, in an old file as in a new one."""
    import hashlib

    stand_in = "old-default"
    monkeypatch.setattr(project_mod, "OLD_DEFAULT_SCHEME_SHA256", hashlib.sha256(stand_in.encode()).hexdigest())
    old = engine.example_project().to_dict()
    old["format_version"] = 5
    for bad in ("foo", "", "distancex"):
        old["optimizer"]["scheme"] = bad
        with pytest.raises(ProjectError, match="istenebilirlik şeması"):
            Project.from_dict(old)
    old["optimizer"]["scheme"] = " Old-Default "   # case and spaces around it do not matter
    q = Project.from_dict(old)
    assert q.optimizer["scheme"] == "distance" and q.to_dict()["format_version"] == 6
    old["optimizer"]["scheme"] = "derringer"
    assert Project.from_dict(old).optimizer["scheme"] == "derringer"
    new = engine.example_project().to_dict()
    new["optimizer"]["scheme"] = "old-default"
    with pytest.raises(ProjectError, match="istenebilirlik şeması"):
        Project.from_dict(new)
    assert engine.example_project().optimizer["scheme"] == "distance"


def test_format_4_file_migrates_without_change():
    d = engine.example_project().to_dict()
    d["format_version"] = 4
    d["responses"][0]["formula"] = "  "                            # empty: dropped, not a formula
    d["worksheet"][0]["excluded_for"] = []                         # empty: dropped
    q = Project.from_dict(d)
    assert "formula" not in q.responses[0] and "excluded_for" not in q.worksheet[0]
    assert q.derived_formulas() == {} and q.to_dict()["format_version"] == 6
    assert [r["Yield"] for r in q.worksheet] == [r["Yield"] for r in d["worksheet"]]


def test_excluded_for_is_a_reserved_name():
    from doe_gui.project import reserved_name

    assert reserved_name("excluded_for") and reserved_name("EXCLUDED_FOR")
    p = engine.example_project()
    p.responses.append({"name": "excluded_for"})
    assert any("ayrılmış" in e for e in p.validate_responses())


# --- GUI == CLI -----------------------------------------------------------------------------
def _cli(tmp_path, cfg: dict, data) -> tuple[int, dict]:
    (tmp_path / "fit.json").write_text(json.dumps(cfg), encoding="utf-8")
    code = cli_main(["fit", "--config", str(tmp_path / "fit.json"), "--data", str(data), "--out",
                     str(tmp_path / "m.json")])
    return code, (json.loads((tmp_path / "m.json").read_text()) if code == 0 else {})


def _csv_without(path, drop: str, out):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        rows = list(csv.DictReader(fh))
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, [k for k in rows[0] if k != drop])
        w.writeheader()
        for r in rows:
            w.writerow({k: v for k, v in r.items() if k != drop})
    return rows


def test_derived_response_gui_equals_cli_and_hand_computed_column(tmp_path):
    """The CLI computes ``derived`` from a CSV without that column; the GUI fit of the stored
    column equals it (atol 1e-12), and both equal a CLI fit of the column computed by hand."""
    p = _ratio_project()
    p.fit["refine"] = False
    fits = engine.fit_all(p)
    tabular.export_csv(p, tmp_path / "ws.csv")
    rows = _csv_without(tmp_path / "ws.csv", "Ratio", tmp_path / "no_ratio.csv")
    cfg = json.loads((EX / "fit.json").read_text(encoding="utf-8"))
    cfg.update(refine=False, responses=["Yield", "Impurity", "Ratio"], derived={"Ratio": "Yield/Impurity"})
    code, m = _cli(tmp_path, cfg, tmp_path / "no_ratio.csv")
    assert code == 0
    np.testing.assert_allclose(fits["Ratio"].model.coef, m["responses"]["Ratio"]["coef"], rtol=0, atol=1e-12)
    assert fits["Ratio"].model.summary["Q2"] == pytest.approx(m["responses"]["Ratio"]["summary"]["Q2"], abs=1e-12)
    with open(tmp_path / "hand.csv", "w", newline="", encoding="utf-8") as fh:   # known result
        w = csv.DictWriter(fh, list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({**r, "Ratio": repr(float(r["Yield"]) / float(r["Impurity"]))})
    hand = {k: v for k, v in cfg.items() if k != "derived"}
    code, h = _cli(tmp_path, hand, tmp_path / "hand.csv")
    np.testing.assert_allclose(h["responses"]["Ratio"]["coef"], m["responses"]["Ratio"]["coef"], rtol=0, atol=1e-12)


@pytest.mark.parametrize("derived, msg", [({"Nope": "[Yield]"}, "not responses"), ({"Ratio": "[Gone]"}, "Gone"),
                                          ({"Ratio": "[Ratio] + 1"}, "itself"), ({"Ratio": 5}, "text"),
                                          ({"Ratio": "[Catalyst] * 2 +"}, "cannot read")])
def test_cli_derived_errors_exit_2(tmp_path, capsys, derived, msg):
    tabular.export_csv(engine.example_project(), tmp_path / "ws.csv")
    cfg = json.loads((EX / "fit.json").read_text(encoding="utf-8"))
    cfg.update(responses=["Yield", "Ratio"], derived=derived)
    assert _cli(tmp_path, cfg, tmp_path / "ws.csv")[0] == 2
    assert msg in capsys.readouterr().err


def test_per_response_exclusion_gui_equals_cli_and_equals_an_empty_value(tmp_path):
    """Rows 3 and 8 left out of Yield only: GUI == CLI ``exclude`` (atol 1e-12) == a fit with
    those Yield values empty; Impurity keeps every run (== the fit without exclusions)."""
    p = engine.example_project()
    p.fit["refine"] = False
    base = engine.fit_all(p)
    for i in (2, 7):
        p.worksheet[i]["excluded_for"] = ["Yield"]
    fits = engine.fit_all(p)
    tabular.export_csv(p, tmp_path / "ws.csv")
    with open(tmp_path / "ws.csv", newline="", encoding="utf-8-sig") as fh:
        order = [int(r["std_order"]) for r in csv.DictReader(fh)]
    numbers = sorted(order.index(p.worksheet[i]["std_order"]) + 1 for i in (2, 7))
    cfg = json.loads((EX / "fit.json").read_text(encoding="utf-8"))
    cfg.update(refine=False, exclude={"Yield": numbers})
    code, m = _cli(tmp_path, cfg, tmp_path / "ws.csv")
    assert code == 0 and m["excluded_for"] == {"Yield": numbers} and "excluded_rows" not in m
    for name in ("Yield", "Impurity"):
        np.testing.assert_allclose(fits[name].model.coef, m["responses"][name]["coef"], rtol=0, atol=1e-12)
    blank = Project.from_dict(p.to_dict())
    for i in (2, 7):
        blank.worksheet[i]["Yield"] = None
        del blank.worksheet[i]["excluded_for"]
    ref = engine.fit_all(blank)
    np.testing.assert_allclose(fits["Yield"].model.coef, ref["Yield"].model.coef, rtol=0, atol=1e-12)
    assert len(fits["Yield"].observed) == 15 and len(fits["Impurity"].observed) == 17
    np.testing.assert_allclose(fits["Impurity"].model.coef, base["Impurity"].model.coef, rtol=0, atol=1e-12)
    assert not np.allclose(fits["Yield"].model.coef, base["Yield"].model.coef, atol=1e-9)
    assert p.numeric_count("Yield") == 15 and engine.distinct_points(p, "Yield") < engine.distinct_points(p)


@pytest.mark.parametrize("exclude, msg", [({"Nope": [1]}, "not responses"), ({"Yield": [0]}, "at least 1"),
                                          ({"Yield": [99]}, "largest"), ({"Yield": 3}, "list")])
def test_cli_exclude_errors_exit_2(tmp_path, capsys, exclude, msg):
    tabular.export_csv(engine.example_project(), tmp_path / "ws.csv")
    cfg = json.loads((EX / "fit.json").read_text(encoding="utf-8"))
    cfg["exclude"] = exclude
    assert _cli(tmp_path, cfg, tmp_path / "ws.csv")[0] == 2
    assert msg in capsys.readouterr().err


# --- renames, kind switches and grid checks (Qt-free helpers) -------------------------------
def test_renames_reach_formulas_and_exclusions():
    p = _ratio_project()
    p.worksheet[0]["excluded_for"] = ["Yield", "Impurity"]
    items = [dict(r) for r in p.responses]
    items[0]["name"], items[1]["name"] = "Impurity", "Yield"           # swap two names
    grids.apply_response_items(p, items, {"Yield": "Impurity", "Impurity": "Yield"})
    assert p.responses[2]["formula"] == "[Impurity] / [Yield]"
    assert p.worksheet[0]["excluded_for"] == ["Impurity", "Yield"]
    p.recompute_derived()
    assert p.worksheet[1]["Ratio"] == p.worksheet[1]["Impurity"] / p.worksheet[1]["Yield"]
    p.responses[2]["formula"] = "[Impurity] * [Temperature]"
    factors = [dict(f) for f in p.factors]
    factors[0]["name"] = "Sıcaklık"
    grids.apply_factor_items(p, factors, {"Temperature": "Sıcaklık"})
    assert p.responses[2]["formula"] == "[Impurity] * [Sıcaklık]"
    items = [dict(r) for r in p.responses[1:]]                        # 'Impurity' (first row) removed
    grids.apply_response_items(p, items, {})
    assert p.worksheet[0]["excluded_for"] == ["Yield"]
    items = [dict(r) for r in p.responses if r["name"] != "Yield"]
    grids.apply_response_items(p, items, {})
    assert "excluded_for" not in p.worksheet[0]
    # the formula keeps the removed name, says so, and its column is emptied (never stale)
    assert p.responses[0]["formula"] == "[Impurity] * [Sıcaklık]"
    assert "Impurity" in p.recompute_derived()["Ratio"] and all(r["Ratio"] is None for r in p.worksheet)


def test_grid_refuses_bad_new_formulas_but_not_old_ones():
    p = _ratio_project()
    old = [dict(r) for r in p.responses]
    for text, why in (("[Ratio] + 1", "döngü"), ("[Gone] * 2", "bir faktör veya yanıt değil"),
                      ("[Yield] +", "okunamadı")):
        new = [dict(r) for r in old]
        new[2]["formula"] = text
        assert why in grids.formula_problem(p, old, new)
    p.factors[2] = {"name": "Catalyst", "kind": "categorical", "levels": ["A", "B"]}
    new = [dict(r) for r in old]
    new[1]["formula"] = "[Catalyst] + 1"
    assert "nitel" in grids.formula_problem(p, old, new)
    new = [dict(r) for r in old]
    new[0]["abbr"] = "Y2"                                             # unrelated edit: not blocked
    assert grids.formula_problem(p, old, new) is None
    assert grids.formula_problem(p, old, [dict(r) for r in old]) is None


def test_qualitative_switch_empties_the_column_and_says_why():
    p = _ratio_project()
    p.responses[2]["formula"] = "[Yield] * [Catalyst]"
    p.factors[2] = {"name": "Catalyst", "kind": "categorical", "levels": ["A", "B"]}
    problems = p.recompute_derived()
    assert "nitel" in problems["Ratio"] and all(r["Ratio"] is None for r in p.worksheet)
    assert any("Ratio" in w and "nitel" in w for w in engine.model_warnings(p, {}))
    assert p.formula_errors() == [f"'Ratio' formülü: {problems['Ratio']}."]


# --- review round 1 ---------------------------------------------------------------------------
def test_huge_integer_cell_in_a_file_never_escapes_as_another_exception():
    """[C1] A hand-made file with A = 10**400 (a JSON integer no float can hold): loading gives an
    empty derived cell, or a Turkish ProjectError, never an OverflowError."""
    d = _ratio_project().to_dict()
    d["worksheet"][0]["Yield"] = 10 ** 400
    q = Project.from_dict(d)
    assert q.worksheet[0]["Ratio"] is None and q.worksheet[1]["Ratio"] is not None
    d["worksheet"][0]["Temperature"] = 10 ** 400      # also through a later step of the load
    d["responses"][2]["formula"] = "[Temperature] * 2"
    try:
        q = Project.from_dict(d)
    except ProjectError:
        pass
    else:
        assert q.worksheet[0]["Ratio"] is None


def test_cli_derived_with_huge_values_gives_empty_cells():
    """[C1] the CLI path: data cells are text, float() of a 400-digit number is inf (no
    OverflowError), and the derived cell is empty."""
    from doe.cli import compute_derived
    from doe.factors import FactorSet

    rows = [{"Temperature": "40", "Time": "10", "Catalyst": "1", "Yield": "1" * 400, "Impurity": "2"},
            {"Temperature": "40", "Time": "10", "Catalyst": "1", "Yield": "3", "Impurity": "2"}]
    fs = FactorSet.from_dicts(engine.example_project().engine_factors())
    compute_derived({"Ratio": "[Yield] / [Impurity] * 1e300"}, rows, fs, ["Yield", "Impurity", "Ratio"])
    assert rows[0]["Ratio"] is None and rows[1]["Ratio"] == 1.5e300


def test_cli_notes_when_derived_replaces_a_differing_column(tmp_path, capsys):
    p = _ratio_project()
    tabular.export_csv(p, tmp_path / "ws.csv")
    cfg = json.loads((EX / "fit.json").read_text(encoding="utf-8"))
    cfg.update(refine=False, responses=["Yield", "Impurity", "Ratio"], derived={"Ratio": "[Yield] / [Impurity]"})
    assert _cli(tmp_path, cfg, tmp_path / "ws.csv")[0] == 0
    assert "note:" not in capsys.readouterr().err                    # same values: silent
    cfg["derived"] = {"Ratio": "[Yield] / [Impurity] + 1"}
    code, _ = _cli(tmp_path, cfg, tmp_path / "ws.csv")
    err = capsys.readouterr().err
    assert code == 0 and "note: derived['Ratio'] replaces the data column 'Ratio'; 17 of 17 values differ" in err


def test_unknown_excluded_for_names_are_dropped_on_load():
    d = engine.example_project().to_dict()
    d["worksheet"][0]["excluded_for"] = ["Yield", "Gone", "Yield"]
    d["worksheet"][1]["excluded_for"] = ["Gone"]
    q = Project.from_dict(d)
    assert q.worksheet[0]["excluded_for"] == ["Yield"] and "excluded_for" not in q.worksheet[1]
    assert sum(len(r.get("excluded_for") or ()) for r in q.worksheet) == 1


def test_a_new_item_taking_a_deleted_name_in_a_formula_is_reported():
    p = _ratio_project()
    grids.apply_response_items(p, [dict(r) for r in p.responses if r["name"] != "Impurity"], {})
    assert "Impurity" in p.formula_problems()["Ratio"]
    notes = grids.apply_response_items(p, [dict(r) for r in p.responses] + [{"name": "Impurity"}], {})
    assert len(notes) == 1 and "'Ratio' formülü silinmiş bir adı kullanıyordu (Impurity)" in notes[0]
    items = [dict(r) for r in p.responses]
    items[2]["name"] = "Oran"                                         # a rename is not reported
    assert grids.apply_response_items(p, items, {"Ratio": "Oran"}) == []
    items = [dict(f) for f in p.factors]
    items[0]["name"] = "Sıcaklık"
    assert grids.apply_factor_items(p, items, {"Temperature": "Sıcaklık"}) == []
