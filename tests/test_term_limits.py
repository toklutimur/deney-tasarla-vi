"""Degree, length and count limits on model terms from untrusted input (``doe.terms.MAX_DEGREE``,
``MAX_TERM_TEXT``, ``MAX_TERMS``): a crafted A^1000, a 5000-factor product or a huge term list in
a .doeproj or the CLI ``models`` key is dropped or rejected at once instead of
hanging the hierarchy check. Every hostile case runs in a child process with a hard timeout (a
hang or a memory blow-up is killed, never wedges the suite); the child times only the guarded
call (imports excluded) and the test requires it to finish under 1 s. Known results: the legal
quadratic and cubic models parse, fit and give the hierarchy warnings they always did."""

import json
import os
import subprocess
import sys
import time
from collections import Counter
from itertools import combinations, combinations_with_replacement
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from doe import terms as T  # noqa: E402
from doe.cli import main as cli_main  # noqa: E402
from doe_gui import engine, tabular  # noqa: E402
from doe_gui.project import Project, ProjectError  # noqa: E402
from doe_gui.resources import examples_dir  # noqa: E402

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
LIMIT_S = 1.0       # the guarded call must finish within this
HARD_TIMEOUT = 60   # the child is killed after this (a hang without the cap)

HOSTILE = {
    "power_1000": ["Temperature^1000"],
    "product_5000": ["*".join(["Temperature"] * 5000)],
    "degree_4": ["Temperature^2*Time^2"],
    "huge_power_digits": ["Temperature^" + "9" * 5000],
    "huge_list": ["Temperature"] * (T.MAX_TERMS + 1),
}


# --- child-process runner -------------------------------------------------------------------
def _run_child(scenario: str, *args) -> dict:
    """Run ``_scn_<scenario>(*args)`` in a fresh interpreter; returns its JSON result with the
    elapsed time of the call alone."""
    code = ("import json, sys, time\n"
            "import doe.cli, doe.optimize, doe_gui.engine, doe_gui.project\n"
            "import test_term_limits as t\n"
            "args = json.loads(sys.argv[1])\n"
            f"fn = getattr(t, '_scn_{scenario}')\n"
            "t0 = time.perf_counter()\n"
            "r = fn(*args)\n"
            "print(json.dumps({'elapsed': time.perf_counter() - t0, 'result': r}))\n")
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT), str(TESTS)]), QT_QPA_PLATFORM="offscreen")
    try:
        out = subprocess.run([sys.executable, "-c", code, json.dumps(args)], capture_output=True, text=True,
                             timeout=HARD_TIMEOUT, cwd=str(ROOT), env=env)
    except subprocess.TimeoutExpired:
        pytest.fail(f"{scenario}{args!r:.80}: still running after {HARD_TIMEOUT} s (no degree cap?)")
    assert out.returncode == 0, out.stderr[-2000:]
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got["elapsed"] < LIMIT_S, f"{scenario}: {got['elapsed']:.2f} s"
    return got["result"]


# --- scenarios (run in the child) -----------------------------------------------------------
def _scn_doeproj(path):
    try:
        Project.load(path)
    except ProjectError as e:
        return {"error": str(e)}
    return {"error": None}


def _scn_engine(case):
    """A project built in memory (not loaded from a file, so no load-time check): the fit and
    the hierarchy check reject the term themselves."""
    p = engine.example_project()
    p.fit["models"] = {"Yield": HOSTILE[case]}
    out = {}
    try:
        engine.fit_all(p)
        out["fit"] = None
    except engine.EngineInputError as e:
        out["fit"] = str(e)
    try:
        engine.hierarchy_missing(p, HOSTILE[case])
        out["hierarchy"] = None
    except T.TermError as e:
        out["hierarchy"] = str(e)
    return out


def _scn_cli(cfg, data, out):
    import contextlib
    import io

    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = cli_main(["fit", "--config", cfg, "--data", data, "--out", out])
    return {"code": code, "stderr": err.getvalue()}


# --- tests ----------------------------------------------------------------------------------
@pytest.mark.parametrize("case", sorted(HOSTILE))
def test_doeproj_hostile_terms_give_turkish_project_error(tmp_path, case):
    d = engine.example_project().to_dict()
    d["fit"]["models"] = {"Yield": HOSTILE[case]}
    path = tmp_path / "p.doeproj"
    path.write_text(json.dumps(d), encoding="utf-8")
    r = _run_child("doeproj", str(path))
    assert r["error"] and r["error"].startswith("Proje dosyası bozuk: model ayarı")
    assert ("en çok" in r["error"]) if case == "huge_list" else ("kübikten büyük" in r["error"])


@pytest.mark.parametrize("case", sorted(HOSTILE))
def test_engine_rejects_hostile_terms_in_memory(case):
    r = _run_child("engine", case)
    assert r["fit"] and "'Yield' yanıtının modeli geçersiz" in r["fit"]
    assert r["hierarchy"]


@pytest.mark.parametrize("case", sorted(HOSTILE))
def test_cli_models_key_rejects_hostile_terms(tmp_path, case):
    p = engine.example_project()
    tabular.export_csv(p, tmp_path / "ws.csv")
    cfg = json.loads((examples_dir() / "fit.json").read_text(encoding="utf-8"))
    cfg["models"] = {"Yield": HOSTILE[case]}
    (tmp_path / "fit.json").write_text(json.dumps(cfg), encoding="utf-8")
    r = _run_child("cli", str(tmp_path / "fit.json"), str(tmp_path / "ws.csv"), str(tmp_path / "m.json"))
    assert r["code"] == 2
    want = {"huge_list": "more than", "product_5000": "longer than", "huge_power_digits": "longer than"}.get(
        case, "degree above 3")
    assert r["stderr"].startswith("error: ") and want in r["stderr"], r["stderr"]


# --- legal models are unchanged -------------------------------------------------------------
NAMES = ["A", "B", "C"]


def test_term_text_limits_known_values():
    assert T.check_term_text("A^3") == 3 and T.check_term_text("A*B*C") == 3 and T.check_term_text("1") == 0
    assert T.check_term_text("A^2*B") == 3 and T.check_term_text("-1") == 0
    assert T.parse_term("A^3", NAMES) == (0, 0, 0) and T.parse_term("B*A^2", NAMES) == (0, 0, 1)
    for bad in ("A^4", "A^2*B^2", "A*B*C*A", "A^1000", "A^0", "A^x", "A^" + "9" * 5000):
        with pytest.raises(T.TermError):
            T.parse_term(bad, NAMES)
    with pytest.raises(T.TermError, match="longer than"):
        T.check_term_text("A" * (T.MAX_TERM_TEXT + 1))
    assert len(T.parse_terms(["A"] * T.MAX_TERMS, NAMES)) == 2  # exactly at the cap: fine
    with pytest.raises(T.TermError, match="more than"):
        T.parse_terms(["A"] * (T.MAX_TERMS + 1), NAMES)


def test_full_cubic_parses_and_quadratic_expansion_unchanged():
    cubic = [T.term_name(t, NAMES) for d in (1, 2, 3) for t in combinations_with_replacement(range(3), d)]
    parsed = T.expand_model(cubic, 3, NAMES)
    assert len(parsed) == 1 + 3 + 6 + 10 == 20 and T.max_order(parsed) == 3
    assert T.expand_model("quadratic", 3) == [(), (0,), (1,), (2,), (0, 1), (0, 2), (1, 2), (0, 0), (1, 1), (2, 2)]


def _reference_missing(p, items):
    """The pre-cap hierarchy check (enumerates every index combination): the reference."""
    fs = engine.factor_set(p)
    parsed = {t: T.parse_term(t, fs.names) for t in items}
    have = set(parsed.values())
    return [(n, T.term_name(s, fs.names)) for n, t in parsed.items() for r in range(1, len(t))
            for s in sorted(set(combinations(t, r))) if s not in have]


def test_hierarchy_missing_equals_combination_reference_on_all_cubic_models():
    p = engine.example_project()
    names = engine.factor_set(p).names
    cubic = [T.term_name(t, names) for d in (1, 2, 3) for t in combinations_with_replacement(range(3), d)]
    # every single term, and some mixed lists
    for items in [[c] for c in cubic] + [cubic, cubic[::2], cubic[1::3], ["Temperature^2*Time", "Time"]]:
        assert engine.hierarchy_missing(p, items) == _reference_missing(p, items)
    assert engine.hierarchy_missing(p, ["Temperature^2*Time"]) == [
        ("Temperature^2*Time", "Temperature"), ("Temperature^2*Time", "Time"),
        ("Temperature^2*Time", "Temperature^2"), ("Temperature^2*Time", "Temperature*Time")]
    assert Counter(t for t, _ in engine.hierarchy_missing(p, ["Temperature*Time*Catalyst"])) == {
        "Temperature*Time*Catalyst": 6}


def test_cubic_model_gui_equals_cli(tmp_path):
    """A cubic per-response model is fitted the same by the GUI and the CLI (atol 1e-12)."""
    p = engine.example_project()
    cubic = ["Temperature", "Time", "Catalyst", "Temperature*Time", "Temperature^2", "Temperature^3",
             "Temperature^2*Time"]
    p.fit["models"] = {"Yield": cubic}
    p.fit["refine"] = False
    t0 = time.perf_counter()
    fits = engine.fit_all(p)
    assert time.perf_counter() - t0 < 5
    tabular.export_csv(p, tmp_path / "ws.csv")
    cfg = json.loads((examples_dir() / "fit.json").read_text(encoding="utf-8"))
    cfg.update(models={"Yield": cubic}, refine=False)
    (tmp_path / "fit.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert cli_main(["fit", "--config", str(tmp_path / "fit.json"), "--data", str(tmp_path / "ws.csv"),
                     "--out", str(tmp_path / "m.json")]) == 0
    m = json.loads((tmp_path / "m.json").read_text())
    assert fits["Yield"].model.term_names == m["responses"]["Yield"]["term_names"] == ["1"] + cubic
    np.testing.assert_allclose(fits["Yield"].model.coef, m["responses"]["Yield"]["coef"], rtol=0, atol=1e-12)
    # a .doeproj with this cubic model saves and loads unchanged
    p.save(tmp_path / "c.doeproj")
    assert Project.load(tmp_path / "c.doeproj").fit["models"] == {"Yield": cubic}
