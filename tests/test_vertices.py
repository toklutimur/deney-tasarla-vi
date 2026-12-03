"""Vertices of the constrained region (doe.constraints.vertices) as D-optimal candidates.

Known results: closed-form vertex lists of small polytopes, the closed-form trial count, and a
D-optimal design whose optimum is a vertex no grid line reaches. Pentagon (coded, [-1, 1]^2):
``x1 + 2 x2 <= 1`` and ``-x1 + 2 x2 <= 1`` keep the polygon (-1,-1), (1,-1), (1,0), (0,0.5),
(-1,0); the two planes meet at (0, 0.5). For a linear model with 3 runs det(X'X) = (2 * area of
the run triangle)^2, and the largest triangle in a convex polygon has its corners at vertices:
(-1,-1), (1,-1), (0,0.5) with area 1.5, so det = 9. Without (0, 0.5) the best triangle has area
1 (det 4): the 2-level grid and its cut points miss the apex.
"""

import csv
import json
from math import comb

import numpy as np
import pytest

from doe.cli import main as cli_main
from doe.constraints import feasible, to_coded, vertex_trials, vertices
from doe.design import build_design
from doe.design.optimal import optimal_design, region_candidates, vertex_points
from doe.factors import Factor, FactorSet
from doe.terms import expand_model

PENT_A = np.array([[1.0, 2.0], [-1.0, 2.0]])
PENT_B = np.array([1.0, 1.0])
PENT = [(PENT_A[0], 1.0), (PENT_A[1], 1.0)]

# the pentagon in natural units on A, B in [0, 10]: coded x = (v - 5) / 5
AB = FactorSet([Factor("A", 0, 10), Factor("B", 0, 10)])
PENT_NAT = [{"coefficients": {"A": 1, "B": 2}, "type": "<=", "rhs": 20},
            {"coefficients": {"A": -1, "B": 2}, "type": "<=", "rhs": 10}]


def _rows(X):
    return {tuple(np.round(r, 12) + 0.0) for r in np.atleast_2d(X)}


def test_natural_pentagon_codes_to_the_coded_one():
    """Same half-planes, scaled by the half range 5 (``to_coded`` keeps natural coefficient units)."""
    for (a, b), (wa, wb) in zip(to_coded(AB, PENT_NAT), PENT):
        assert np.allclose(a, 5 * wa) and b == pytest.approx(5 * wb)


def test_pentagon_vertices_closed_form():
    assert _rows(vertices(PENT_A, PENT_B)) == {(-1, -1), (1, -1), (1, 0), (0, 0.5), (-1, 0)}
    assert vertices(PENT_A, PENT_B).shape == (5, 2)                       # no duplicates
    assert _rows(vertices(PENT_A, PENT_B, min_active=2)) == {(0, 0.5)}    # only where both planes meet
    assert _rows(vertices(PENT_A, PENT_B, min_active=1)) == {(1, 0), (0, 0.5), (-1, 0)}


def test_three_d_vertices_closed_form():
    """x1 + x2 <= 1 and x1 - x2 <= 1 in [-1, 1]^3: the (x1, x2) polygon (-1,-1), (0,-1), (1,0),
    (0,1), (-1,1) times x3 = +-1; the planes meet on the line x1 = 1, x2 = 0."""
    A = np.array([[1.0, 1.0, 0.0], [1.0, -1.0, 0.0]])
    b = np.array([1.0, 1.0])
    poly = [(-1, -1), (0, -1), (1, 0), (0, 1), (-1, 1)]
    assert _rows(vertices(A, b)) == {(u, v, w) for u, v in poly for w in (-1, 1)}
    assert _rows(vertices(A, b, min_active=2)) == {(1, 0, -1), (1, 0, 1)}


def test_degenerate_vertex_is_listed_once():
    """x1 + x2 <= 0, x1 - x2 <= 0, x1 <= 0 all pass through (0, 0): region x1 <= -|x2|, vertices
    (0, 0), (-1, -1), (-1, 1); (0, 0) lies on three planes and is listed once."""
    A = np.array([[1.0, 1.0], [1.0, -1.0], [1.0, 0.0]])
    b = np.zeros(3)
    V = vertices(A, b)
    assert _rows(V) == {(0, 0), (-1, -1), (-1, 1)} and V.shape[0] == 3
    assert np.all(feasible(V, list(zip(A, b))))
    assert _rows(vertices(A, b, min_active=2)) == {(0, 0)}


def test_parallel_planes_do_not_meet():
    """x1 <= 0.5 and 2 x1 <= 0.4 are parallel: no vertex where both are active."""
    A = np.array([[1.0, 0.0], [2.0, 0.0]])
    assert vertices(A, np.array([0.5, 0.4]), min_active=2).shape == (0, 2)
    assert _rows(vertices(A, np.array([0.5, 0.4]))) == {(-1, -1), (-1, 1), (0.2, -1), (0.2, 1)}


def test_trial_count_and_cap():
    # sum_s C(m, s) C(n, s) 2^(n - s): m = 2, n = 2 -> 4 + 2*2*2 + 1*1*1 = 13
    assert vertex_trials(2, 2) == 13 and vertex_trials(2, 2, min_active=2) == 1
    assert vertex_trials(20, 10, 2) == sum(comb(20, s) * comb(10, s) * 2 ** (10 - s) for s in range(2, 11))
    assert vertices(PENT_A, PENT_B, max_trials=12).shape == (0, 2)       # 13 > 12: nothing, our choice
    assert vertices(PENT_A, PENT_B, max_trials=13).shape == (5, 2)


def test_region_candidates_include_the_two_plane_vertex():
    terms = expand_model("linear", 2)
    cand = region_candidates(2, terms, constraints=PENT)
    assert _rows(cand) == {(-1, -1), (1, -1), (1, 0), (-1, 0), (0, 0.5)}
    assert cand.shape[0] == 5                                              # deduplicated


def test_d_optimal_optimum_is_the_vertex():
    terms = expand_model("linear", 2)
    d = optimal_design(2, terms, 3, constraints=PENT, seed=1)
    assert d.info["log_det"] == pytest.approx(np.log(9.0), abs=1e-12)
    assert (0.0, 0.5) in _rows(d.coded)


def test_d_optimal_with_vertices_never_worse():
    """Adding vertices only adds candidates: on random two-constraint regions the best log det
    over the same starts never drops (the exchange is greedy, so compare the converged best of
    several starts against the subset run with the same seed)."""
    rng = np.random.Generator(np.random.MT19937(4))
    terms = expand_model("interaction", 3)
    used = 0
    for _ in range(20):
        cons = [(rng.uniform(-1, 1, 3), float(rng.uniform(0.2, 1.0))) for _ in range(2)]
        full = region_candidates(3, terms, constraints=cons)
        verts = vertex_points(candidate_grid3(), cons)
        assert np.all(feasible(full, cons))
        if verts.shape[0] == 0:
            continue
        without = full[~np.isin(np.arange(full.shape[0]), _index_of(full, verts))]
        a = optimal_design(3, terms, 8, candidates=full, constraints=cons, n_starts=8, seed=2)
        b = optimal_design(3, terms, 8, candidates=without, constraints=cons, n_starts=8, seed=2)
        assert a.info["log_det"] >= b.info["log_det"] - 0.01
        used += 1
    assert used >= 3   # several random pairs of planes meet inside the cube


def candidate_grid3():
    from doe.design.optimal import candidate_grid
    return candidate_grid(3, expand_model("interaction", 3))


def _index_of(full, verts):
    keys = _rows(verts)
    return [i for i, r in enumerate(full) if tuple(np.round(r, 12) + 0.0) in keys]


def test_vertices_cross_the_qualitative_levels():
    """A 3-level qualitative factor C next to the pentagon: the apex appears once per level."""
    cat = {2: 3}
    terms = expand_model("linear", 3)
    cons = [(np.array([1.0, 2.0, 0.0]), 1.0), (np.array([-1.0, 2.0, 0.0]), 1.0)]
    cand = region_candidates(3, terms, categorical=cat, constraints=cons)
    apex = [tuple(r) for r in np.round(cand, 12) if r[0] == 0 and r[1] == 0.5]
    assert sorted(a[2] for a in apex) == [-1.0, 0.0, 1.0]


def test_no_vertices_with_one_constraint_or_none():
    """One constraint: its vertices are cut points already (``boundary_points``); nothing new.
    Without constraints the candidate set is the plain grid (unchanged results)."""
    terms = expand_model("linear", 2)
    from doe.design.optimal import candidate_grid
    grid = candidate_grid(2, terms)
    assert vertex_points(grid, [PENT[0]]).shape == (0, 2)
    assert vertex_points(grid, []).shape == (0, 2)
    assert np.array_equal(region_candidates(2, terms), grid)


def test_cli_and_build_design_reach_the_vertex(tmp_path):
    d, diag = build_design(AB, {"type": "d_optimal", "model": "linear", "runs": 3, "seed": 1,
                                "constraints": PENT_NAT})
    assert (5.0, 7.5) in {tuple(np.round(r, 9)) for r in AB.to_natural(d.coded)}
    factors = [{"name": "A", "low": 0, "high": 10}, {"name": "B", "low": 0, "high": 10}]
    cfg = tmp_path / "d.json"
    cfg.write_text(json.dumps({"factors": factors, "design": {"type": "d_optimal", "model": "linear", "runs": 3,
                                                              "seed": 1, "center_points": 0,
                                                              "constraints": PENT_NAT}}), encoding="utf-8")
    assert cli_main(["design", "--config", str(cfg), "--out", str(tmp_path / "d.csv")]) == 0
    with open(tmp_path / "d.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert {(float(r["A"]), float(r["B"])) for r in rows} >= {(5.0, 7.5)}


def test_gui_engine_equals_cli_with_vertices(tmp_path):
    from doe_gui import engine
    from doe_gui.project import Project

    design = {"type": "d_optimal", "runs": 4, "model": "linear", "seed": 3, "starts": 4,
              "center_points": 0, "replicates": 1, "randomize": True}
    factors = [{"name": "A", "low": 0, "high": 10}, {"name": "B", "low": 0, "high": 10}]
    cfg = tmp_path / "d.json"
    cfg.write_text(json.dumps({"factors": factors, "design": {**design, "constraints": PENT_NAT}}), encoding="utf-8")
    assert cli_main(["design", "--config", str(cfg), "--out", str(tmp_path / "d.csv")]) == 0
    with open(tmp_path / "d.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    p = Project()
    p.factors = [{"name": "A", "unit": "", "kind": "continuous", "low": 0, "high": 10},
                 {"name": "B", "unit": "", "kind": "continuous", "low": 0, "high": 10}]
    p.responses = [{"name": "Y", "unit": ""}]
    p.constraints = json.loads(json.dumps(PENT_NAT))
    p.design.update(design)
    engine.apply_design(p, engine.generate_design(p))
    assert len(p.worksheet) == len(rows) == 4
    for g, c in zip(p.worksheet, rows):
        assert g["run_order"] == int(c["run_order"])
        assert g["A"] == pytest.approx(float(c["A"]), abs=1e-12)
        assert g["B"] == pytest.approx(float(c["B"]), abs=1e-12)
    assert any(g["A"] == pytest.approx(5.0) and g["B"] == pytest.approx(7.5) for g in p.worksheet)


# --- cost caps, cache, progress (review G2 C1/N1) --------------------------------------------

def _many(m, n, seed=0):
    """m random constraints on n factors that keep the box centre (natural units, [0, 10])."""
    rng = np.random.Generator(np.random.MT19937(seed))
    out = []
    for _ in range(m):
        a = rng.choice([-1.0, 1.0], n) * rng.uniform(0.5, 2.0, n)
        out.append({"coefficients": {f"F{j}": float(a[j]) for j in range(n)}, "type": "<=",
                    "rhs": float(5 * a.sum() + rng.uniform(1.0, 3.0))})
    return FactorSet([Factor(f"F{j}", 0, 10) for j in range(n)]), out


def test_system_count_closed_form_and_cap():
    from doe.constraints import MAX_VERTEX_SYSTEMS, vertex_systems, vertices_fit

    # sum_s C(m, s) C(n, s), s >= 2: 17 x 6 -> 136*15 + 680*20 + 2380*15 + 6188*6 + 12376 = 100 844
    assert vertex_systems(17, 6, 2) == 100_844 and vertex_systems(2, 2, 2) == 1
    assert MAX_VERTEX_SYSTEMS == 10_000
    assert vertices_fit(10, 6, 2) and not vertices_fit(11, 6, 2) and not vertices_fit(17, 6, 2)
    assert vertices(PENT_A, PENT_B, max_systems=0).shape == (0, 2)     # over the cap: nothing


def test_seventeen_constraints_on_six_factors_stay_fast():
    """Review G2 C1: 17 constraints on 6 factors used to take ~15 s per enumeration (100 844
    cond + solve pairs, repeated per refinement grid and per comparison candidate). CPU seconds
    (process_time), as in test_gui_qa3."""
    import time

    from doe.design.select import candidate_designs

    fs, cons = _many(17, 6)
    coded = to_coded(fs, cons)
    A = np.array([a for a, _ in coded]); b = np.array([c for _, c in coded])
    t0 = time.process_time()
    assert vertices(A, b, min_active=2).shape == (0, 6)
    stats = {}
    region_candidates(6, expand_model("interaction", 6), constraints=coded, stats=stats)
    assert stats["vertices_skipped"] is True and stats["vertices_added"] == 0
    t1 = time.process_time()
    candidate_designs(fs, "screening", {"constraints": cons})
    t2 = time.process_time()
    assert t1 - t0 < 1.0, f"enumeration took {t1 - t0:.2f} s CPU"
    assert t2 - t1 < 5.0, f"design comparison took {t2 - t1:.2f} s CPU"


def test_vertices_are_computed_once_per_constraint_set(monkeypatch):
    import doe.design.optimal as opt

    calls = []
    real = opt.vertices
    monkeypatch.setattr(opt, "vertices", lambda *a, **k: calls.append(1) or real(*a, **k))
    monkeypatch.setattr(opt, "_VERTEX_CACHE", {})
    fs, cons = _many(4, 3, seed=7)
    coded = to_coded(fs, cons)
    terms = expand_model("quadratic", 3)
    first = region_candidates(3, terms, constraints=coded)
    for _ in range(3):
        assert np.array_equal(region_candidates(3, terms, constraints=coded), first)
    build_design(fs, {"type": "d_optimal", "model": "quadratic", "runs": 12, "seed": 1, "constraints": cons})
    assert len(calls) == 1


def test_every_system_is_a_progress_checkpoint():
    """One tick per (constraint set, free set) pair: exactly vertex_systems of them, so a GUI
    run can be cancelled inside the enumeration."""
    from doe import progress
    from doe.constraints import vertex_systems

    fs, cons = _many(6, 4, seed=3)
    coded = to_coded(fs, cons)
    A = np.array([a for a, _ in coded]); b = np.array([c for _, c in coded])
    ticks = []
    with progress.watching(lambda share: ticks.append(share)):
        vertices(A, b, min_active=2)
    assert len(ticks) == vertex_systems(6, 4, 2) == 15 * 6 + 20 * 4 + 15 * 1

    class Stop(Exception):
        pass

    def stop(_share):
        raise Stop
    with progress.watching(stop), pytest.raises(Stop):
        vertices(A, b, min_active=2)


def test_vertices_dropped_at_the_candidate_cap_are_reported(monkeypatch):
    """Pentagon with a 4-point cap: the grid and cut points fill it, the apex (0, 0.5) is left
    out, and the design info and the GUI's Turkish note say so."""
    import doe.design.optimal as opt
    from doe_gui import engine

    monkeypatch.setattr(opt, "MAX_CANDIDATES", 4)
    stats = {}
    cand = region_candidates(2, expand_model("linear", 2), constraints=PENT, stats=stats)
    assert (0.0, 0.5) not in _rows(cand)
    assert stats == {"vertices_added": 0, "vertices_dropped": 1, "vertices_skipped": False}
    d = optimal_design(2, expand_model("linear", 2), 3, constraints=PENT, seed=1)
    assert d.info["vertices"]["vertices_dropped"] == 1
    notes = engine.design_notes({"info": d.info})
    assert len(notes) == 1 and "1 köşe noktası aday kümeye alınmadı" in notes[0]
    skipped = engine.design_notes({"info": {"vertices": {"vertices_skipped": True}}})
    assert len(skipped) == 1 and "10.000 denklem sistemi" in skipped[0]
    assert engine.design_notes({"info": {}}) == []


def test_unconstrained_design_info_has_no_vertex_entry():
    d = optimal_design(2, expand_model("linear", 2), 3, seed=1)
    assert "vertices" not in d.info
    d = optimal_design(2, expand_model("linear", 2), 3, constraints=PENT, seed=1)
    assert d.info["vertices"] == {"vertices_added": 1, "vertices_dropped": 0, "vertices_skipped": False}


def test_cache_misses_after_an_edit():
    """Review G2 round 2: the cached vertices must follow a changed limit and changed factor
    bounds in the same process. Closed forms (coded):
    * PENT: x1 + 2 x2 <= 1, -x1 + 2 x2 <= 1 meet at (0, 0.5);
    * rhs 1 -> 0.5 in the second: 4 x2 = 1.5, so (0.25, 0.375);
    * PENT_NAT with A on [2, 12] (same half range, centre 7): a + 2b <= 0.6, -a + 2b <= 1.4
      meet at (-0.4, 0.5), still the natural point (5, 7.5)."""
    from doe.design.optimal import region_vertices

    terms = expand_model("linear", 2)
    assert (0.0, 0.5) in _rows(region_candidates(2, terms, constraints=PENT))   # cached now
    edited = [PENT[0], (PENT_A[1], 0.5)]
    cand = _rows(region_candidates(2, terms, constraints=edited))
    assert (0.25, 0.375) in cand and (0.0, 0.5) not in cand
    assert _rows(region_vertices(edited, 2)[0]) == {(0.25, 0.375)}
    shifted = FactorSet([Factor("A", 2, 12), Factor("B", 0, 10)])
    coded = to_coded(shifted, PENT_NAT)
    assert np.allclose(coded[0][0], PENT_A[0] * 5) and np.allclose(coded[1][0], PENT_A[1] * 5)   # same A
    cand = _rows(region_candidates(2, terms, constraints=coded))
    assert (-0.4, 0.5) in cand and (0.0, 0.5) not in cand
    d, _ = build_design(shifted, {"type": "d_optimal", "model": "linear", "runs": 3, "seed": 1,
                                  "constraints": PENT_NAT})
    assert (5.0, 7.5) in {tuple(np.round(r, 9)) for r in shifted.to_natural(d.coded)}


def test_cached_vertices_cannot_be_changed_by_a_caller():
    from doe.design.optimal import region_vertices

    V, _ = region_vertices(PENT, 2)
    V[:] = 9.0
    V.setflags(write=True)
    assert _rows(region_vertices(PENT, 2)[0]) == {(0.0, 0.5)}


def test_just_under_the_system_cap_stays_within_seconds():
    """The worst case the cap allows: 10 constraints on 6 factors, 7947 systems (~1 s CPU)."""
    import time

    from doe.constraints import vertex_systems, vertices_fit

    fs, cons = _many(10, 6)
    coded = to_coded(fs, cons)
    A = np.array([a for a, _ in coded]); b = np.array([c for _, c in coded])
    assert vertices_fit(10, 6, 2) and vertex_systems(10, 6, 2) == 7947
    t0 = time.process_time()
    V = vertices(A, b, min_active=2)
    took = time.process_time() - t0
    assert V.shape[0] > 0 and np.all(feasible(V, coded))
    assert took < 3.0, f"10 x 6 enumeration took {took:.2f} s CPU"
