"""Qt-free tests of the GUI's engine bridge, project file and table I/O.

The key check: the GUI path (``doe_gui.engine``) gives the same design, fit
and optimisation numbers as the CLI on the shipped example.
"""

import csv
import json

import numpy as np
import pytest

from doe.cli import main as cli_main
from doe.design import DesignError
from doe_gui import engine, tabular
from doe_gui.project import Project, ProjectError, parse_number
from doe_gui.resources import examples_dir
from doe_gui.texts import error_message

EX = examples_dir()


@pytest.fixture(scope="module")
def cli_run(tmp_path_factory):
    out = tmp_path_factory.mktemp("cli")
    assert cli_main(["design", "--config", str(EX / "design.json"), "--out", str(out / "design.csv")]) == 0
    import importlib.util
    spec = importlib.util.spec_from_file_location("mk", EX / "make_responses.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.main([str(EX / "design.json"), str(out / "design.csv"), str(out / "responses.csv")]) == 0
    assert cli_main(["fit", "--config", str(EX / "fit.json"), "--data", str(out / "responses.csv"),
                     "--out", str(out / "model.json")]) == 0
    assert cli_main(["optimize", "--model", str(out / "model.json"), "--config", str(EX / "optimize.json"),
                     "--out", str(out / "result.json")]) == 0
    with open(out / "responses.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return {"rows": rows, "model": json.loads((out / "model.json").read_text()),
            "result": json.loads((out / "result.json").read_text())}


@pytest.fixture(scope="module")
def gui_run():
    p = engine.example_project()
    fits = engine.fit_all(p)
    res = engine.run_optimization(p, fits)
    return p, fits, res


def test_example_design_and_data_equal_cli(cli_run, gui_run):
    p, _, _ = gui_run
    assert len(p.worksheet) == len(cli_run["rows"]) == 17
    for g, c in zip(p.worksheet, cli_run["rows"]):
        assert g["run_order"] == int(c["run_order"]) and g["std_order"] == int(c["std_order"])
        assert g["run_type"] == c["run_type"]
        for name in ("Temperature", "Time", "Catalyst", "Yield", "Impurity"):
            assert g[name] == float(c[name])
    diag = p.design_result["diagnostics"]
    assert diag["n_runs"] == 17 and diag["n_terms"] == 10 and 0 < diag["d_efficiency"] <= 100


def test_example_fit_equals_cli(cli_run, gui_run):
    _, fits, _ = gui_run
    assert set(fits) == set(cli_run["model"]["responses"]) == {"Yield", "Impurity"}
    for name, fr in fits.items():
        c = cli_run["model"]["responses"][name]
        g = fr.to_dict()
        assert g["term_names"] == c["term_names"]
        np.testing.assert_allclose(g["coef"], c["coef"], rtol=0, atol=1e-12)
        for key in ("R2", "R2adj", "Q2", "model_validity", "reproducibility", "s_residual"):
            assert g["summary"][key] == pytest.approx(c["summary"][key], abs=1e-12), key
        assert g["refinement"] == c["refinement"]
        # observed/predicted series used by the plots are the engine's own
        np.testing.assert_allclose(np.array(fr.observed) - np.array(fr.predicted), fr.model.residuals,
                                   atol=1e-12)


def test_example_optimum_equals_cli(cli_run, gui_run):
    _, _, res = gui_run
    c = cli_run["result"]
    for k, v in c["x_natural"].items():
        assert res["x_natural"][k] == pytest.approx(v, abs=1e-12)
    assert res["desirability"] == pytest.approx(c["desirability"], abs=1e-12)
    for k, v in c["predicted"].items():
        assert res["predicted"][k] == pytest.approx(v, abs=1e-12)
    assert res["monte_carlo"]["probability_of_failure"] == c["monte_carlo"]["probability_of_failure"]
    assert res["monte_carlo"]["per_response"] == c["monte_carlo"]["per_response"]
    assert len(res["starts"]) == len(c["starts"])


def test_contour_grid_matches_model(gui_run):
    p, fits, res = gui_run
    X, Y, Z = engine.contour_grid(p, fits, res, "Yield", "Temperature", "Time", n=5)
    assert X[0, 0] == 40 and X[0, -1] == 80 and Y[0, 0] == 10 and Y[-1, 0] == 50
    x = np.array(res["x_coded"], dtype=float)
    x[0], x[1] = 1.0, -1.0
    assert Z[0, -1] == pytest.approx(fits["Yield"].model.predict(x[None, :])[0], abs=1e-12)
    with pytest.raises(engine.EngineInputError):
        engine.contour_grid(p, fits, res, "Yield", "Time", "Time")


def test_project_round_trip(tmp_path, gui_run):
    p = gui_run[0]
    path = tmp_path / "a" / "proje.doeproj"
    p.save(path)
    q = Project.load(path)
    assert q.to_dict() == p.to_dict()
    assert "Örnek" in path.read_text(encoding="utf-8")  # stored as real UTF-8, not \u escapes
    with pytest.raises(ProjectError):
        Project.from_dict({"format": "something-else"})
    (tmp_path / "bad.doeproj").write_text("{not json", encoding="utf-8")
    with pytest.raises(ProjectError, match="okunamadı"):
        Project.load(tmp_path / "bad.doeproj")


def test_factor_validation_messages():
    p = Project()
    assert p.validate_factors() == ["En az bir faktör tanımlayın."]
    p.factors = [{"name": "A", "kind": "continuous", "low": "10", "high": "5"},
                 {"name": "A", "kind": "continuous", "low": "x", "high": "1"},
                 {"name": "", "kind": "continuous", "low": 0, "high": 1},
                 {"name": "K", "kind": "categorical", "levels": ["a", "b", "a"]}]
    errs = p.validate_factors()
    assert any("üst değer alt değerden büyük" in e for e in errs)
    assert any("birden fazla" in e for e in errs)
    assert any("sayı olmalı" in e for e in errs)
    assert any("ad boş" in e for e in errs)
    assert any("farklı olmalı" in e for e in errs)
    with pytest.raises(ProjectError):
        p.engine_factors()
    p.factors = [{"name": "A", "low": "1,5", "high": "2,5"}]
    assert p.engine_factors() == [{"name": "A", "low": 1.5, "high": 2.5}]
    p.responses = [{"name": "A"}]
    assert any("kullanılmış" in e for e in p.validate_responses())


def test_parse_number():
    assert parse_number("1,5") == 1.5 and parse_number(" 2.25 ") == 2.25 and parse_number("") is None
    assert parse_number("−3") == -3.0
    with pytest.raises(ValueError):
        parse_number("abc")


@pytest.mark.parametrize("suffix", [".csv", ".xlsx"])
def test_table_export_import_round_trip(tmp_path, gui_run, suffix):
    p = Project.from_dict(gui_run[0].to_dict())
    path = tmp_path / f"ws{suffix}"
    (tabular.export_csv if suffix == ".csv" else tabular.export_xlsx)(p, path)
    q = Project.from_dict(p.to_dict())
    q.worksheet = []
    assert tabular.import_table(q, tabular.read_table(path)) == 17
    assert q.worksheet == p.worksheet


def test_exported_csv_feeds_the_cli(tmp_path, gui_run):
    p = gui_run[0]
    tabular.export_csv(p, tmp_path / "ws.csv")
    assert cli_main(["fit", "--config", str(EX / "fit.json"), "--data", str(tmp_path / "ws.csv"),
                     "--out", str(tmp_path / "m.json")]) == 0
    m = json.loads((tmp_path / "m.json").read_text())
    np.testing.assert_allclose(m["responses"]["Yield"]["coef"], gui_run[1]["Yield"].model.coef, atol=1e-12)


def test_import_turkish_excel_csv(tmp_path):
    p = Project()
    p.factors = [{"name": "A", "kind": "continuous", "low": 0, "high": 1}]
    p.responses = [{"name": "Y", "unit": "%"}]
    (tmp_path / "t.csv").write_text("A;Y (%)\n0,5;1,25\n1;\n", encoding="utf-8")
    assert tabular.import_table(p, tabular.read_table(tmp_path / "t.csv")) == 2
    assert p.worksheet[0]["A"] == 0.5 and p.worksheet[0]["Y"] == 1.25 and p.worksheet[1]["Y"] is None
    (tmp_path / "u.csv").write_text("B,Y\n1,2\n", encoding="utf-8")
    with pytest.raises(ProjectError, match="faktör sütunları yok"):
        tabular.import_table(p, tabular.read_table(tmp_path / "u.csv"))


def test_clipboard_parse():
    assert tabular.parse_clipboard("1\t2\r\n3\t4\r\n") == [["1", "2"], ["3", "4"]]


def test_engine_errors_become_turkish():
    p = Project()
    p.factors = [{"name": "A", "kind": "continuous", "low": 0, "high": 1}]
    p.design.update(type="box_behnken")
    with pytest.raises(DesignError) as ei:
        engine.generate_design(p)
    assert error_message(ei.value).startswith("Box-Behnken tasarımı en az 3 faktör")
    p.design.update(type="d_optimal", runs=2, model="quadratic")
    with pytest.raises(DesignError) as ei:
        engine.generate_design(p)
    assert "Deney sayısı model terim sayısından az olamaz" in error_message(ei.value)
    assert "matris tekil" in error_message(np.linalg.LinAlgError("Singular matrix"))
    with pytest.raises(engine.EngineInputError, match="Çalışma tablosu boş"):
        engine.fit_all(p)


def test_fit_needs_data_and_goals(gui_run):
    p = Project.from_dict(gui_run[0].to_dict())
    for r in p.worksheet:
        r["Yield"] = r["Impurity"] = None
    with pytest.raises(engine.EngineInputError, match="en az 2"):
        engine.fit_all(p)
    q = Project.from_dict(gui_run[0].to_dict())
    q.goals = {}
    with pytest.raises(engine.EngineInputError, match="hedef"):
        engine.run_optimization(q, gui_run[1])



@pytest.mark.parametrize("lim", [{"fixed": "abc"}, {"lower": "x"}, {"upper": "1..2"}])
def test_non_numeric_optimizer_limits_are_rejected(gui_run, lim):
    """[N1] A non-numeric bound/fixed value from a file must not silently become NaN."""
    p = Project.from_dict(gui_run[0].to_dict())
    p.optimizer["limits"] = {"Temperature": lim}
    with pytest.raises(engine.EngineInputError, match="Temperature.*sayı değil"):
        engine.run_optimization(p, gui_run[1])
    p.optimizer["limits"] = {}
    p.optimizer["monte_carlo"]["distributions"] = {"Time": {"type": "normal", "sd": "x"}}
    with pytest.raises(engine.EngineInputError, match="Monte Carlo"):
        engine.run_optimization(p, gui_run[1])


# --- 1.3: project format v2, include column, candidate designs ------------------------
def _v1(data: dict) -> dict:
    """A format-1 file as app version 1.2 wrote it (no exp_name/include/abbr/objective/models)."""
    d = json.loads(json.dumps(data))
    d["format_version"] = 1
    for row in d["worksheet"]:
        row.pop("exp_name"), row.pop("include")
    for key in ("objective", "fraction_p", "levels"):
        d["design"].pop(key)
    d.pop("constraints")
    d["fit"].pop("models")
    return d


def test_version_1_project_migrates_on_load(tmp_path, gui_run):
    p = gui_run[0]
    old = _v1(p.to_dict())
    assert all("include" not in r for r in old["worksheet"])
    (tmp_path / "old.doeproj").write_text(json.dumps(old), encoding="utf-8")
    q = Project.load(tmp_path / "old.doeproj")
    assert [r["exp_name"] for r in q.worksheet] == [f"N{r['std_order']}" for r in q.worksheet]
    assert all(r["include"] is True for r in q.worksheet)
    assert q.design["objective"] == "" and q.fit["models"] == {}
    assert q.to_dict()["format_version"] == 6
    assert q.to_dict() == p.to_dict()  # the migrated file equals what 1.3 writes for the same project
    fits = engine.fit_all(q)
    np.testing.assert_allclose(fits["Yield"].model.coef, gui_run[1]["Yield"].model.coef, atol=1e-12)


@pytest.mark.parametrize("bad", [{"include": "yes"}, {"exp_name": 5}])
def test_new_row_fields_are_type_checked(gui_run, bad):
    data = gui_run[0].to_dict()
    data["worksheet"][0].update(bad)
    with pytest.raises(ProjectError, match="Proje dosyası bozuk"):
        Project.from_dict(data)


def test_excluded_rows_gui_equals_cli_and_subset(tmp_path, gui_run):
    """Rows marked 'Hariç' are left out: engine.fit_all == CLI fit on the exported CSV (its
    include column) == a fit on the project without those rows."""
    p = Project.from_dict(gui_run[0].to_dict())
    for i in (2, 9):
        p.worksheet[i]["include"] = False
    p.fit["refine"] = False
    fits = engine.fit_all(p)
    tabular.export_csv(p, tmp_path / "ws.csv")
    cfg = json.loads((EX / "fit.json").read_text(encoding="utf-8"))
    cfg["refine"] = False
    (tmp_path / "fit.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert cli_main(["fit", "--config", str(tmp_path / "fit.json"), "--data", str(tmp_path / "ws.csv"),
                     "--out", str(tmp_path / "m.json")]) == 0
    m = json.loads((tmp_path / "m.json").read_text())
    assert m["excluded_rows"] == [3, 10]
    sub = Project.from_dict(p.to_dict())
    sub.worksheet = [r for r in sub.worksheet if r["include"]]
    ref = engine.fit_all(sub)
    for name, fr in fits.items():
        np.testing.assert_allclose(fr.model.coef, m["responses"][name]["coef"], atol=1e-12)
        np.testing.assert_allclose(fr.model.coef, ref[name].model.coef, atol=1e-12)
        assert fr.model.summary["Q2"] == pytest.approx(m["responses"][name]["summary"]["Q2"], abs=1e-12)
        assert len(fr.observed) == 15
    full = engine.fit_all(Project.from_dict({**p.to_dict(), "worksheet": [{**r, "include": True}
                                                                          for r in p.to_dict()["worksheet"]]}))
    assert not np.allclose(full["Yield"].model.coef, fits["Yield"].model.coef, atol=1e-9)
    # every row excluded: a Turkish message, not a crash
    for r in p.worksheet:
        r["include"] = False
    with pytest.raises(engine.EngineInputError, match="Hariç"):
        engine.fit_all(p)


def test_include_survives_table_round_trip_and_turkish_headers(tmp_path, gui_run):
    p = Project.from_dict(gui_run[0].to_dict())
    p.worksheet[0]["include"] = False
    p.worksheet[1]["exp_name"] = "=HYPERLINK(1)"
    tabular.export_csv(p, tmp_path / "ws.csv")
    assert "'=HYPERLINK(1)" in (tmp_path / "ws.csv").read_text(encoding="utf-8-sig")  # still guarded
    q = Project.from_dict(p.to_dict())
    tabular.import_table(q, tabular.read_table(tmp_path / "ws.csv"))
    assert q.worksheet == p.worksheet
    r = Project()
    r.factors = [{"name": "A", "kind": "continuous", "low": 0, "high": 1}]
    r.responses = [{"name": "Y"}]
    (tmp_path / "t.csv").write_text("Deney No;Deney Adı;Çalışma Sırası;Dahil/Hariç;A;Y\n"
                                    "1;K1;2;Dahil;0;1\n2;K2;1;Hariç;1;2\n", encoding="utf-8")
    tabular.import_table(r, tabular.read_table(tmp_path / "t.csv"))
    assert [(x["std_order"], x["run_order"], x["exp_name"], x["include"]) for x in r.worksheet] == \
        [(1, 2, "K1", True), (2, 1, "K2", False)]
    (tmp_path / "u.csv").write_text("A,Y,include\n0,1,belki\n", encoding="utf-8")
    with pytest.raises(ProjectError, match="Dahil/Hariç"):
        tabular.import_table(r, tabular.read_table(tmp_path / "u.csv"))


def test_candidate_designs_gui_equals_cli(tmp_path, gui_run):
    p = gui_run[0]
    options = {"center_points": 3, "max_runs": 30}
    gui = engine.candidate_designs(p, "rsm", options)
    cfg = {"factors": p.engine_factors(), "objective": "rsm", "options": options}
    (tmp_path / "c.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert cli_main(["designs", "--config", str(tmp_path / "c.json"), "--out", str(tmp_path / "o.json")]) == 0
    cli = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    assert gui == cli
    # the stored settings rebuild exactly the compared candidate (wizard -> worksheet)
    for c in gui["candidates"]:
        q = Project.from_dict(p.to_dict())
        q.design.update(engine.settings_from_request(c["request"]))
        assert engine.design_request(q.design) == {**c["request"], "randomize": True}
        assert len(engine.generate_design(q)["rows"]) == c["total_runs"]


# --- 1.3 increment B: per-response models ---------------------------------------------
REDUCED = {"Yield": ["Temperature", "Time", "Catalyst", "Temperature*Time", "Temperature^2"],
           "Impurity": ["Temperature", "Catalyst"]}


@pytest.mark.parametrize("refine", [False, True])
def test_per_response_models_gui_equals_cli(tmp_path, gui_run, refine):
    """fit.models / the CLI's ``models``: each response is fitted with its own term list; the
    GUI equals the CLI (atol 1e-12) and equals a fit of that response alone with ``model`` set
    to the same list (the known result the per-response path must reproduce)."""
    p = Project.from_dict(gui_run[0].to_dict())
    p.fit.update(refine=refine, models={k: list(v) for k, v in REDUCED.items()})
    fits = engine.fit_all(p)
    tabular.export_csv(p, tmp_path / "ws.csv")
    cfg = json.loads((EX / "fit.json").read_text(encoding="utf-8"))
    cfg.update(refine=refine, models=REDUCED)
    (tmp_path / "fit.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert cli_main(["fit", "--config", str(tmp_path / "fit.json"), "--data", str(tmp_path / "ws.csv"),
                     "--out", str(tmp_path / "m.json")]) == 0
    m = json.loads((tmp_path / "m.json").read_text())
    for name, fr in fits.items():
        np.testing.assert_allclose(fr.model.coef, m["responses"][name]["coef"], rtol=0, atol=1e-12)
        assert fr.model.term_names == m["responses"][name]["term_names"]
        assert fr.model.summary["Q2"] == pytest.approx(m["responses"][name]["summary"]["Q2"], abs=1e-12)
        single = {**cfg, "responses": [name], "model": REDUCED[name]}
        single.pop("models")
        (tmp_path / "s.json").write_text(json.dumps(single), encoding="utf-8")
        assert cli_main(["fit", "--config", str(tmp_path / "s.json"), "--data", str(tmp_path / "ws.csv"),
                         "--out", str(tmp_path / "s_out.json")]) == 0
        s = json.loads((tmp_path / "s_out.json").read_text())
        np.testing.assert_allclose(fr.model.coef, s["responses"][name]["coef"], rtol=0, atol=1e-12)
    if not refine:
        assert fits["Yield"].model.term_names == ["1"] + REDUCED["Yield"]
        assert fits["Impurity"].model.term_names == ["1", "Temperature", "Catalyst"]
        assert engine.model_term_names(p, "Impurity") == ["1", "Temperature", "Catalyst"]
    # a response without an entry keeps the global model
    p.fit["models"] = {"Impurity": REDUCED["Impurity"]}
    p.fit["refine"] = False
    fits2 = engine.fit_all(p)
    assert len(fits2["Yield"].model.terms) == 10 and len(fits2["Impurity"].model.terms) == 3


def test_per_response_model_errors(tmp_path, gui_run):
    p = Project.from_dict(gui_run[0].to_dict())
    p.fit["models"] = {"Yield": ["Temperature", "Pressure"]}
    with pytest.raises(engine.EngineInputError, match="Modeli düzenle"):
        engine.fit_all(p)
    p.fit["models"] = {"Gone": ["Temperature"]}  # left over after a rename: ignored by the GUI
    assert set(engine.fit_all(p)) == {"Yield", "Impurity"}
    tabular.export_csv(gui_run[0], tmp_path / "ws.csv")
    cfg = json.loads((EX / "fit.json").read_text(encoding="utf-8"))
    for models in ({"Gone": ["Temperature"]}, {"Yield": "Temperature"}, {"Yield": ["Pressure"]}):
        (tmp_path / "f.json").write_text(json.dumps({**cfg, "models": models}), encoding="utf-8")
        assert cli_main(["fit", "--config", str(tmp_path / "f.json"), "--data", str(tmp_path / "ws.csv"),
                         "--out", str(tmp_path / "m.json")]) == 2


def test_model_editor_helpers(gui_run):
    p = Project.from_dict(gui_run[0].to_dict())
    p.fit["model"] = "interaction"
    assert engine.default_term_names(p) == ["Temperature", "Time", "Catalyst", "Temperature*Time",
                                            "Temperature*Catalyst", "Time*Catalyst"]
    choices = engine.term_choices(p)
    assert len(choices) == 9 and choices[-3:] == ["Temperature^2", "Time^2", "Catalyst^2"]
    assert engine.hierarchy_missing(p, ["Temperature", "Time", "Temperature*Time", "Time^2"]) == []
    assert engine.hierarchy_missing(p, ["Time", "Temperature*Time", "Catalyst^2"]) == [
        ("Temperature*Time", "Temperature"), ("Catalyst^2", "Catalyst")]


# --- qualitative factor with 3 levels (1.5): GUI == CLI ------------------------------------

QUAL_FACTORS = [{"name": "Solvent", "kind": "categorical", "levels": ["Water", "EtOH", "MeCN"]},
                {"name": "Temp", "low": 20, "high": 60}]
QUAL_EFFECT = {"Water": 1.0, "EtOH": 6.0, "MeCN": 2.0}


def _qual_y(solvent, temp, i):
    t = (float(temp) - 40.0) / 20.0
    return QUAL_EFFECT[solvent] + 1.5 * t - 2.0 * (t - 0.2) ** 2 + 0.05 * ((i * 7) % 5 - 2)


@pytest.fixture(scope="module")
def qual_runs(tmp_path_factory):
    """The same 3-level study through the CLI (files) and the GUI engine (in memory)."""
    out = tmp_path_factory.mktemp("qual")
    design = {"type": "d_optimal", "runs": 12, "model": "quadratic", "seed": 3, "starts": 4,
              "center_points": 3, "replicates": 1, "randomize": True}
    (out / "design.json").write_text(json.dumps({"factors": QUAL_FACTORS, "design": design}))
    assert cli_main(["design", "--config", str(out / "design.json"), "--out", str(out / "design.csv")]) == 0
    with open(out / "design.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    with open(out / "data.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Solvent", "Temp", "Y"])
        for i, r in enumerate(rows):
            w.writerow([r["Solvent"], r["Temp"], repr(_qual_y(r["Solvent"], r["Temp"], i))])
    fit_cfg = {"factors": QUAL_FACTORS, "responses": ["Y"], "model": "quadratic", "refine": True}
    (out / "fit.json").write_text(json.dumps(fit_cfg))
    assert cli_main(["fit", "--config", str(out / "fit.json"), "--data", str(out / "data.csv"),
                     "--out", str(out / "model.json")]) == 0
    opt_cfg = {"goals": {"Y": {"goal": "maximize", "low": 0, "target": 8}},
               "monte_carlo": {"n": 2000, "seed": 1, "distributions": {"Temp": {"type": "normal", "sd": 1.0}}}}
    (out / "opt.json").write_text(json.dumps(opt_cfg))
    assert cli_main(["optimize", "--model", str(out / "model.json"), "--config", str(out / "opt.json"),
                     "--out", str(out / "result.json")]) == 0

    p = Project()
    p.factors = [{"name": "Solvent", "unit": "", "kind": "categorical", "levels": ["Water", "EtOH", "MeCN"]},
                 {"name": "Temp", "unit": "°C", "kind": "continuous", "low": 20, "high": 60}]
    p.responses = [{"name": "Y", "unit": ""}]
    p.design.update(design)
    gen = engine.generate_design(p)
    engine.apply_design(p, gen)
    for i, row in enumerate(p.worksheet):
        row["Y"] = _qual_y(row["Solvent"], row["Temp"], i)
    p.fit.update(model="quadratic", refine=True)
    p.goals = {"Y": {"goal": "maximize", "low": 0, "target": 8, "high": None, "weight": 1, "critical": False}}
    p.optimizer["monte_carlo"] = {"enabled": True, "n": 2000, "seed": 1, "residual_noise": True,
                                  "distributions": {"Temp": {"type": "normal", "sd": 1.0}}}
    fits = engine.fit_all(p)
    res = engine.run_optimization(p, fits)
    return {"rows": rows, "model": json.loads((out / "model.json").read_text()),
            "result": json.loads((out / "result.json").read_text()), "project": p, "fits": fits, "res": res}


def test_qualitative_design_equals_cli(qual_runs):
    p, rows = qual_runs["project"], qual_runs["rows"]
    assert len(p.worksheet) == len(rows) == 15
    for g, c in zip(p.worksheet, rows):
        assert g["run_order"] == int(c["run_order"]) and g["std_order"] == int(c["std_order"])
        assert g["Solvent"] == c["Solvent"] and g["Temp"] == float(c["Temp"])
    assert {r["Solvent"] for r in p.worksheet} == {"Water", "EtOH", "MeCN"}   # every level in the design


def test_qualitative_fit_equals_cli(qual_runs):
    g = qual_runs["fits"]["Y"].to_dict()
    c = qual_runs["model"]["responses"]["Y"]
    assert g["term_names"] == c["term_names"] and g["column_names"] == c["column_names"]
    assert "Solvent[EtOH]" in g["column_names"] and "Solvent[MeCN]" in g["column_names"]
    np.testing.assert_allclose(g["coef"], c["coef"], rtol=0, atol=1e-12)
    for key in ("R2", "R2adj", "Q2", "model_validity", "reproducibility", "s_residual"):
        assert g["summary"][key] == pytest.approx(c["summary"][key], abs=1e-12), key
    assert g["refinement"] == c["refinement"]
    for lv, v in c["level_effects"]["Solvent"].items():
        assert g["level_effects"]["Solvent"][lv] == pytest.approx(v, abs=1e-12)
    rows = engine.coefficient_rows(qual_runs["fits"]["Y"].model)
    ref = [r for r in rows if r[0] == "Solvent[Water] (referans)"]
    assert ref and ref[0][1] == pytest.approx(-(g["coef"][1] + g["coef"][2]), abs=1e-12)
    # the reference row (effect, SE, CI, p) is GUI == CLI too, and is what the table shows
    gr, = g["reference_coefficients"]
    cr, = c["reference_coefficients"]
    assert gr["term"] == cr["term"] == "Solvent[Water]" and gr["after"] == cr["after"]
    for key in ("coef", "se", "ci_low", "ci_high", "p"):
        assert gr[key] == pytest.approx(cr[key], abs=1e-12), key
    assert ref[0][1:] == [gr["coef"], gr["se"], gr["ci_low"], gr["ci_high"], gr["p"]]
    assert all(v is not None and np.isfinite(v) for v in ref[0][1:])


def test_qualitative_optimum_equals_cli(qual_runs):
    res, c = qual_runs["res"], qual_runs["result"]
    assert res["x_natural"]["Solvent"] == c["x_natural"]["Solvent"] == "EtOH"   # best level mean
    assert res["x_natural"]["Temp"] == pytest.approx(c["x_natural"]["Temp"], abs=1e-12)
    assert res["desirability"] == pytest.approx(c["desirability"], abs=1e-12)
    assert res["monte_carlo"]["probability_of_failure"] == c["monte_carlo"]["probability_of_failure"]
    assert len(res["starts"]) == len(c["starts"])


def test_qualitative_fixed_level_and_bad_values(qual_runs):
    p = Project.from_dict(qual_runs["project"].to_dict())
    p.optimizer["limits"] = {"Solvent": {"fixed": "MeCN"}}
    res = engine.run_optimization(p, qual_runs["fits"])
    assert res["x_natural"]["Solvent"] == "MeCN"
    p.optimizer["limits"] = {"Solvent": {"fixed": "Acetone"}}
    with pytest.raises(engine.EngineInputError, match="Water, EtOH, MeCN"):
        engine.run_optimization(p, qual_runs["fits"])
    p.worksheet[0]["Solvent"] = "Acetone"
    with pytest.raises(engine.EngineInputError, match="seviyelerinden biri değil"):
        engine.fit_all(p)


# --- project format 3: levels list -------------------------------------------------------------

def test_format_2_categorical_migrates_to_levels():
    old = {"format": "doeproj", "format_version": 2, "name": "x",
           "factors": [{"name": "K", "kind": "categorical", "low": "a", "high": "b"},
                       {"name": "T", "kind": "continuous", "low": 0, "high": 1}]}
    p = Project.from_dict(old)
    assert p.factors[0] == {"name": "K", "kind": "categorical", "levels": ["a", "b"]}
    assert p.factors[1] == {"name": "T", "kind": "continuous", "low": 0, "high": 1}
    assert p.to_dict()["format_version"] == 6
    assert p.engine_factors()[0] == {"name": "K", "kind": "categorical", "levels": ["a", "b"]}


@pytest.mark.parametrize("levels, ok", [(["a", "b", "c"], True), (["a"], False), (["a", "a", "b"], False),
                                        (["a", "", "c"], False)])
def test_levels_validation(levels, ok):
    p = Project()
    p.factors = [{"name": "K", "kind": "categorical", "levels": levels}]
    assert (p.validate_factors() == []) is ok


@pytest.mark.parametrize("bad", ["a, b", [["a"], "b"], [str(i) for i in range(51)]])
def test_levels_are_type_checked(bad):
    data = {"format": "doeproj", "format_version": 3,
            "factors": [{"name": "K", "kind": "categorical", "levels": bad}]}
    with pytest.raises(ProjectError, match="Proje dosyası bozuk"):
        Project.from_dict(data)


def test_project_max_levels_equals_engine():
    from doe.factors import MAX_LEVELS as ENGINE_MAX
    from doe_gui.project import MAX_LEVELS
    assert MAX_LEVELS == ENGINE_MAX


# --- 1.5: linear constraints (project format 4) ---------------------------------------------
CON_FACTORS = [{"name": "Temp", "low": 20, "high": 80}, {"name": "Time", "low": 10, "high": 60}]
CONS = [{"coefficients": {"Temp": 1.0, "Time": 1.0}, "type": "<=", "rhs": 110.0}]


def _con_y(temp, time, i):
    """Maximum at coded (0.8, 0.8) = (74, 55): Temp + Time = 129 > 110, outside the constraint."""
    t, s = (float(temp) - 50.0) / 30.0, (float(time) - 35.0) / 25.0
    return 80.0 - 5.0 * (t - 0.8) ** 2 - 4.0 * (s - 0.8) ** 2 + 0.03 * ((i * 5) % 7 - 3)


@pytest.fixture(scope="module")
def con_runs(tmp_path_factory):
    """One constrained study through the CLI (files) and the GUI engine (in memory)."""
    out = tmp_path_factory.mktemp("con")
    design = {"type": "d_optimal", "runs": 10, "model": "quadratic", "seed": 5, "starts": 4,
              "center_points": 3, "replicates": 1, "randomize": True}
    (out / "design.json").write_text(json.dumps({"factors": CON_FACTORS, "design": {**design, "constraints": CONS}}))
    assert cli_main(["design", "--config", str(out / "design.json"), "--out", str(out / "design.csv")]) == 0
    with open(out / "design.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    with open(out / "data.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["Temp", "Time", "Y"])
        for i, r in enumerate(rows):
            w.writerow([r["Temp"], r["Time"], repr(_con_y(r["Temp"], r["Time"], i))])
    (out / "fit.json").write_text(json.dumps({"factors": CON_FACTORS, "responses": ["Y"], "model": "quadratic"}))
    assert cli_main(["fit", "--config", str(out / "fit.json"), "--data", str(out / "data.csv"),
                     "--out", str(out / "model.json")]) == 0
    opt_cfg = {"goals": {"Y": {"goal": "maximize", "low": 60, "target": 100}}, "constraints": CONS,
               "monte_carlo": {"n": 3000, "seed": 2, "distributions": {"Temp": {"type": "normal", "sd": 1.0}}}}
    (out / "opt.json").write_text(json.dumps(opt_cfg))
    assert cli_main(["optimize", "--model", str(out / "model.json"), "--config", str(out / "opt.json"),
                     "--out", str(out / "result.json")]) == 0
    options = {"constraints": CONS, "seed": 1}
    (out / "designs.json").write_text(json.dumps({"factors": CON_FACTORS, "objective": "rsm", "options": options}))
    assert cli_main(["designs", "--config", str(out / "designs.json"), "--out", str(out / "cands.json")]) == 0

    p = Project()
    p.factors = [{"name": "Temp", "unit": "°C", "kind": "continuous", "low": 20, "high": 80},
                 {"name": "Time", "unit": "dk", "kind": "continuous", "low": 10, "high": 60}]
    p.responses = [{"name": "Y", "unit": ""}]
    p.constraints = json.loads(json.dumps(CONS))
    p.design.update(design)
    gen = engine.generate_design(p)
    engine.apply_design(p, gen)
    for i, row in enumerate(p.worksheet):
        row["Y"] = _con_y(row["Temp"], row["Time"], i)
    p.fit.update(model="quadratic")
    p.goals = {"Y": {"goal": "maximize", "low": 60, "target": 100, "high": None, "weight": 1, "critical": False}}
    p.optimizer["monte_carlo"] = {"enabled": True, "n": 3000, "seed": 2, "residual_noise": True,
                                  "distributions": {"Temp": {"type": "normal", "sd": 1.0}}}
    fits = engine.fit_all(p)
    res = engine.run_optimization(p, fits)
    return {"rows": rows, "model": json.loads((out / "model.json").read_text()),
            "result": json.loads((out / "result.json").read_text()),
            "cands": json.loads((out / "cands.json").read_text()), "options": options,
            "project": p, "fits": fits, "res": res}


def test_constrained_design_equals_cli_and_is_feasible(con_runs):
    p, rows = con_runs["project"], con_runs["rows"]
    assert len(p.worksheet) == len(rows) == 13
    for g, c in zip(p.worksheet, rows):
        assert g["run_order"] == int(c["run_order"]) and g["std_order"] == int(c["std_order"])
        assert g["Temp"] == float(c["Temp"]) and g["Time"] == float(c["Time"])
        assert g["Temp"] + g["Time"] <= 110 + 1e-9
    assert max(g["Temp"] + g["Time"] for g in p.worksheet) == pytest.approx(110)  # runs on the boundary


def test_constrained_fit_and_optimum_equal_cli(con_runs):
    g, c = con_runs["fits"]["Y"].to_dict(), con_runs["model"]["responses"]["Y"]
    np.testing.assert_allclose(g["coef"], c["coef"], rtol=0, atol=1e-12)
    res, cr = con_runs["res"], con_runs["result"]
    for name in ("Temp", "Time"):
        assert res["x_natural"][name] == pytest.approx(cr["x_natural"][name], abs=1e-12)
    assert res["desirability"] == pytest.approx(cr["desirability"], abs=1e-12)
    assert res["constraints"][0]["value"] == pytest.approx(cr["constraints"][0]["value"], abs=1e-12)
    mc, cmc = res["monte_carlo"], cr["monte_carlo"]
    assert mc["probability_of_failure"] == cmc["probability_of_failure"]
    assert mc["outside_constraints"] == cmc["outside_constraints"]
    assert len(res["starts"]) == len(cr["starts"])
    # the unconstrained maximum (74, 55) is outside: the optimum lies on Temp + Time = 110
    lhs = res["x_natural"]["Temp"] + res["x_natural"]["Time"]
    assert lhs <= 110 + 1e-9 and lhs == pytest.approx(110, abs=1e-3)
    assert all(s["x_natural"]["Temp"] + s["x_natural"]["Time"] <= 110 + 1e-9 for s in res["starts"])


def test_constrained_candidate_designs_equal_cli(con_runs):
    gui = engine.candidate_designs(con_runs["project"], "rsm", con_runs["options"])
    cli = con_runs["cands"]
    assert [c["key"] for c in gui["candidates"]] == [c["key"] for c in cli["candidates"]] == ["d_optimal"]
    assert gui["skipped"] == cli["skipped"]
    reasons = {s["key"]: s["reason"] for s in gui["skipped"]}
    assert set(reasons) == {"ccf", "ccc", "bbd"} and "3 factors" in reasons["bbd"]
    assert "outside the constraints" in reasons["ccf"] and "outside the constraints" in reasons["ccc"]
    for a, b in zip(gui["candidates"], cli["candidates"]):
        assert a["total_runs"] == b["total_runs"]
        assert a["d_efficiency"] == pytest.approx(b["d_efficiency"], abs=1e-12)


def test_format_3_design_constraints_move_to_the_project():
    old = {"format": "doeproj", "format_version": 3, "name": "x", "factors": CON_FACTORS,
           "design": {"type": "d_optimal", "constraints": CONS}}
    p = Project.from_dict(old)
    assert p.constraints == CONS and "constraints" not in p.design
    d = p.to_dict()
    assert d["format_version"] == 6 and d["constraints"] == CONS and "constraints" not in d["design"]
    assert Project.from_dict(d).constraints == CONS
    for v in (1, 2):
        assert Project.from_dict({**old, "format_version": v}).constraints == CONS
    assert Project.from_dict({"format": "doeproj", "format_version": 1}).constraints == []


@pytest.mark.parametrize("bad", [
    "A + B <= 1",
    [{"coefficients": {"Temp": "1"}, "rhs": 1}],
    [{"coefficients": {"Temp": float("inf")}, "rhs": 1}],
    [{"coefficients": {"Temp": 1}, "rhs": float("nan")}],
    [{"coefficients": {"Temp": 1}, "rhs": 1, "type": "<"}],
    [{"coefficients": {"Temp": 1}, "rhs": 1, "formula": "__import__('os')"}],
    [{"coefficients": [1, 2], "rhs": 1}],
    [{"coefficients": {"Temp": 1}, "rhs": 1}] * 21,
    [{"coefficients": {f"f{i}": 1 for i in range(1001)}, "rhs": 1}],
])
def test_constraints_are_type_checked(bad):
    for data in ({"format": "doeproj", "format_version": 4, "constraints": bad},
                 {"format": "doeproj", "format_version": 3, "design": {"constraints": bad}}):
        with pytest.raises(ProjectError, match="Proje dosyası bozuk"):
            Project.from_dict(data)


def test_constraint_text_and_validation_messages():
    from doe_gui.project import constraint_text
    c = {"coefficients": {"B": -2.0, "A": 1.0, "C": 0.0}, "type": ">=", "rhs": 10.5}
    assert constraint_text(c, ["A", "B", "C"]) == "A − 2 × B ≥ 10.5"
    assert constraint_text({"coefficients": {"A": -1}, "rhs": 3}) == "−A ≤ 3"
    p = Project()
    p.factors = [{"name": "A", "kind": "continuous", "low": 0, "high": 1},
                 {"name": "K", "kind": "categorical", "levels": ["x", "y"]}]
    p.constraints = [{"coefficients": {"A": 1, "Gone": 2}, "rhs": 1},
                     {"coefficients": {"K": 1}, "rhs": 1}, {"coefficients": {"A": 0}, "rhs": 1}]
    errs = p.validate_constraints()
    assert any("Kısıt 1" in e and "Gone" in e for e in errs)
    assert any("Kısıt 2" in e and "nitel" in e for e in errs)
    assert any("Kısıt 3" in e and "sıfırdan farklı" in e for e in errs)
    with pytest.raises(engine.EngineInputError, match="Kısıtlar kullanılamıyor"):
        engine.generate_design(p)


def test_constraint_engine_errors_become_turkish():
    from doe.constraints import ConstraintError
    assert error_message(DesignError("3 of 11 runs of the ccd design lie outside the constraints; x")).startswith(
        "Bu tasarımın bazı deneyleri kısıtların dışında")
    assert error_message(ValueError("the constraints leave no feasible factor setting inside")).startswith(
        "Kısıtlar, optimizasyon sınırları")
    assert error_message(ConstraintError("constraint 1: no point inside the factor ranges satisfies it")).startswith(
        "Bir kısıt faktör aralıkları")


def test_project_max_constraints_equals_engine():
    from doe.constraints import MAX_CONSTRAINTS as ENGINE_MAX
    from doe_gui.project import MAX_CONSTRAINTS
    assert MAX_CONSTRAINTS == ENGINE_MAX
