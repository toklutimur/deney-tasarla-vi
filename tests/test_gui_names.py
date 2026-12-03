"""Factor and response names: case-insensitive, Turkish-aware duplicate check (``same_name``)
and the load-time strip of leading/trailing spaces (``Project.from_dict``). Synthetic projects."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from doe_gui import engine  # noqa: E402
from doe_gui.grids import apply_factor_items, apply_response_items, name_problem  # noqa: E402
from doe_gui.project import Project, same_name  # noqa: E402


@pytest.mark.parametrize("a, b", [("İz", "iz"), ("I", "ı"), ("I", "i"), ("İ", "i"), ("Temp", "TEMP"),
                                  ("Sıcaklık", "SICAKLIK"), ("sıcaklık", "SICAKLIK"), ("Çözücü", "çözücü"),
                                  ("Su  oranı", "SU ORANI")])
def test_same_name_folds_case_and_turkish_letters(a, b):
    assert same_name(a, b) and same_name(b, a)


@pytest.mark.parametrize("a, b", [("Yield", "Yield2"), ("A", "B"), ("Temp", "Time"), ("iz", "is")])
def test_same_name_keeps_different_names_apart(a, b):
    assert not same_name(a, b)


def test_name_problem_refuses_a_case_only_twin_in_the_same_table():
    old = [{"name": "Temp"}, {"name": "Time"}]
    msg = name_problem(old, [{"name": "Temp"}, {"name": "TEMP"}], [], "faktör")
    assert msg and "'TEMP'" in msg and "'Temp'" in msg and "büyük/küçük" in msg
    assert name_problem([{"name": "iz"}], [{"name": "iz"}, {"name": "İZ"}], [], "faktör")
    assert name_problem([{"name": "ı"}], [{"name": "ı"}, {"name": "I"}], [], "yanıt")


def test_name_problem_refuses_a_case_only_twin_of_the_other_table():
    msg = name_problem([{"name": "A"}], [{"name": "yield"}], ["Yield"], "faktör")
    assert msg and "yanıt" in msg and "'Yield'" in msg


def test_a_name_may_change_its_own_case():
    old = [{"name": "Temp"}, {"name": "Time"}]
    assert name_problem(old, [{"name": "TEMP"}, {"name": "Time"}], [], "faktör") is None


def test_loaded_case_only_pair_still_opens_and_other_edits_pass():
    """Older files may hold 'Y' and 'y': they load, and editing or deleting around them works;
    only a new or edited name is checked."""
    p = engine.example_project()
    d = p.to_dict()
    d["responses"].append({"name": "yield", "unit": ""})
    q = Project.from_dict(d)
    assert "Yield" in q.response_names and "yield" in q.response_names
    items = [dict(r) for r in q.responses]
    items[0]["unit"] = "%"                            # an unrelated edit
    apply_response_items(q, items, {})
    assert q.responses[0]["unit"] == "%"
    assert q.response_names.index("yield") == 2
    items = [dict(r) for r in q.responses]
    del items[1]                                      # delete the row between the pair: 'yield' moves up
    assert name_problem(q.responses, items, q.factor_names, "yanıt") is None
    f_items = [dict(f) for f in q.factors]
    apply_factor_items(q, f_items, {})                # factor table untouched: no complaint


def test_grid_refuses_a_case_only_rename(app_win):
    win, app = app_win
    win.go_to(2)
    g = win.current_page().grid
    before = list(win.project.response_names)
    g.table.item(1, 0).setText("YIELD")
    for _ in range(4):
        app.processEvents()
    assert win.project.response_names == before
    assert win.messages[-1][0] == "Ad kullanılamaz" and "büyük/küçük" in win.messages[-1][1]


@pytest.fixture
def app_win(tmp_path):
    from PySide6.QtCore import QSettings

    from gui_support import dispose
    from doe_gui.app import make_app
    from doe_gui.mainwindow import MainWindow

    app = make_app()
    w = MainWindow(settings=QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), interactive=False)
    p = engine.example_project()
    engine.simulate_example_responses(p)
    w.set_project(p, None)
    yield w, app
    dispose(w)


# --- item: leading/trailing spaces in names from older files are stripped on load ---------------
def _spaced_dict():
    """The example with 'Time ' (factor) and ' Yield' (response) spelt with spaces everywhere a
    name is used, as an older file or a hand edit could hold them."""
    p = engine.example_project()
    engine.simulate_example_responses(p)
    clean = p.to_dict()
    d = p.to_dict()
    ren = {"Time": "Time ", "Yield": " Yield"}
    d["factors"][1]["name"] = "Time "
    d["responses"][0]["name"] = " Yield"
    for row in d["worksheet"]:
        for old, new in ren.items():
            row[new] = row.pop(old)
    d["worksheet"][2]["excluded_for"] = [" Yield"]
    d["responses"].append({"name": "Ratio", "formula": "[ Yield] / [Time ]", "derived": True})
    d["fit"]["models"] = {" Yield": ["1", "Time", "Temperature", "Time*Temperature"]}
    d["goals"][" Yield"] = d["goals"].pop("Yield")
    d["optimizer"]["limits"] = {"Time ": {"lower": 45.0, "upper": 55.0}}
    d["optimizer"]["monte_carlo"]["distributions"] = {"Time ": {"type": "normal", "sd": 0.5}}
    d["constraints"] = [{"coefficients": {"Time ": 1.0, "Temperature": 1.0}, "type": "<=", "rhs": 200.0}]
    return clean, d


def test_load_strips_names_and_renames_every_use():
    clean, d = _spaced_dict()
    p = Project.from_dict(d)
    assert p.factor_names == ["Temperature", "Time", "Catalyst"]
    assert p.response_names == ["Yield", "Impurity", "Ratio"]
    assert [r["Time"] for r in p.worksheet] == [r["Time"] for r in clean["worksheet"]]
    assert [r["Yield"] for r in p.worksheet] == [r["Yield"] for r in clean["worksheet"]]
    assert not any(k in r for r in p.worksheet for k in ("Time ", " Yield"))
    assert p.worksheet[2]["excluded_for"] == ["Yield"]
    assert p.responses[2]["formula"] == "[Yield] / [Time]"
    assert p.worksheet[0]["Ratio"] == clean["worksheet"][0]["Yield"] / clean["worksheet"][0]["Time"]
    assert p.worksheet[2]["Ratio"] == clean["worksheet"][2]["Yield"] / clean["worksheet"][2]["Time"]
    assert list(p.fit["models"]) == ["Yield"] and set(p.goals) == {"Yield", "Impurity"}
    assert p.optimizer["limits"] == {"Time": {"lower": 45.0, "upper": 55.0}}
    assert p.optimizer["monte_carlo"]["distributions"] == {"Time": {"type": "normal", "sd": 0.5}}
    assert p.constraints[0]["coefficients"] == {"Time": 1.0, "Temperature": 1.0}
    assert not p.validate_factors() and not p.validate_responses() and not p.formula_problems()


def test_stripped_project_fits_like_the_clean_one():
    """Known result: after the strip the fit equals the fit of the same data saved without spaces."""
    clean, d = _spaced_dict()
    d["worksheet"][2].pop("excluded_for")
    d["responses"].pop()
    d["fit"]["models"] = {}
    fits = engine.fit_all(Project.from_dict(d))
    ref = engine.fit_all(Project.from_dict(clean))
    for name in ("Yield", "Impurity"):
        a, b = fits[name].model, ref[name].model
        assert a.to_dict() == b.to_dict() and len(a.coefficients) > 3
        assert fits[name].predicted == ref[name].predicted


def test_strip_that_would_collide_keeps_the_spaces():
    """Our choice: 'A' and 'A ' both in the file -> 'A ' keeps its spaces (nothing merged or
    lost) and validation reports the duplicate, as before the migration."""
    p = engine.example_project()
    d = p.to_dict()
    d["factors"][1]["name"] = "Temperature "
    for row in d["worksheet"]:
        row["Temperature "] = row.pop("Time")
    q = Project.from_dict(d)
    assert q.factor_names == ["Temperature", "Temperature ", "Catalyst"]
    assert [r["Temperature "] for r in q.worksheet] == [r["Time"] for r in p.to_dict()["worksheet"]]
    assert any("birden fazla" in e for e in q.validate_factors())
    d["responses"][0]["name"] = " include"          # a reserved row key: never merged into it
    q = Project.from_dict(d)
    assert q.response_names[0] == " include"
    assert all(r["include"] is True for r in q.worksheet)


def test_saved_stripped_project_loads_unchanged(tmp_path):
    _, d = _spaced_dict()
    p = Project.from_dict(d)
    p.save(tmp_path / "a.doeproj")
    assert Project.load(tmp_path / "a.doeproj").to_dict() == p.to_dict()
