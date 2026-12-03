import numpy as np
import pytest

from doe.design import (
    PB_SIZES,
    DesignError,
    box_behnken,
    build_design,
    central_composite,
    design_diagnostics,
    fractional_factorial,
    full_factorial,
    optimal_design,
    plackett_burman,
)
from doe.design.diagnostics import SingularDesignError, log_det
from doe.design.factorial import min_aberration_generators
from doe.factors import Factor, FactorSet
from doe.terms import expand_model, model_matrix


# --- full factorial -------------------------------------------------------

def test_full_factorial_two_level_standard_order():
    d = full_factorial(2, 3)
    assert d.coded.shape == (8, 3)
    assert d.coded[:4].tolist() == [[-1, -1, -1], [1, -1, -1], [-1, 1, -1], [1, 1, -1]]
    X = model_matrix(d.coded, expand_model("interaction", 3))
    assert np.allclose(X.T @ X, 8 * np.eye(7))


def test_full_factorial_mixed_levels():
    d = full_factorial([3, 2])
    assert d.coded.shape == (6, 2)
    assert sorted(set(d.coded[:, 0])) == [-1.0, 0.0, 1.0]


# --- fractional factorial -------------------------------------------------

def test_2_7_4_is_resolution_III():
    d = fractional_factorial(7, 4)
    assert d.coded.shape == (8, 7)
    assert d.info["resolution"] == 3
    assert len(d.info["defining_relation"]) == 16  # I + 2^4 - 1 words
    # saturated resolution III: all 7 columns orthogonal
    assert np.allclose(d.coded.T @ d.coded, 8 * np.eye(7))


def test_2_5_1_is_resolution_V():
    d = fractional_factorial(5, 1)
    assert d.info["resolution"] == 5
    assert d.info["generators"] == ["E=ABCD"]
    assert d.info["defining_relation"] == ["I", "ABCDE"]
    X = model_matrix(d.coded, expand_model("interaction", 5))
    assert np.allclose(X.T @ X, 16 * np.eye(16))  # all 2FIs clear of each other


@pytest.mark.parametrize(
    "k,p,wlp",
    [
        (6, 2, {"4": 3}),
        (7, 2, {"4": 1, "5": 2}),
        (7, 3, {"4": 7}),
        (8, 3, {"4": 3, "5": 4}),
        (9, 4, {"4": 6, "5": 8, "8": 1}),
    ],
)
def test_minimum_aberration_word_length_patterns(k, p, wlp):
    # Published minimum-aberration patterns (Chen, Sun & Wu 1993, Table 1).
    d = fractional_factorial(k, p)
    assert d.info["word_length_pattern"] == wlp
    assert d.info["minimum_aberration_verified"] is True


def test_generator_search_is_cached():
    min_aberration_generators.cache_clear()
    fractional_factorial(8, 4)
    fractional_factorial(8, 4)
    assert min_aberration_generators.cache_info().hits >= 1


def test_user_generators_and_bad_generators():
    d = fractional_factorial(4, 1, ["D=-ABC"])
    assert d.info["defining_relation"] == ["I", "ABCD"]
    assert np.allclose(d.coded[:, 3], -d.coded[:, 0] * d.coded[:, 1] * d.coded[:, 2])
    with pytest.raises(DesignError):
        fractional_factorial(4, 1, ["D=A"])
    with pytest.raises(DesignError):
        fractional_factorial(8, 5)  # 8 runs cannot hold 8 factors


# --- Plackett-Burman --------------------------------------------------------

def test_pb12_columns_orthogonal():
    x = plackett_burman(11, 12).coded
    assert np.array_equal(x.T @ x, 12 * np.eye(11))
    assert np.all(x.sum(axis=0) == 0)


@pytest.mark.parametrize("n", PB_SIZES)
def test_all_pb_sizes_orthogonal(n):
    x = plackett_burman(n - 1, n).coded
    assert x.shape == (n, n - 1)
    assert np.allclose(x.T @ x, n * np.eye(n - 1))


def test_pb_picks_smallest_size():
    assert plackett_burman(9).n_runs == 12
    with pytest.raises(DesignError):
        plackett_burman(40)


# --- CCD / BBD ------------------------------------------------------------

def test_ccd_rotatable_alpha():
    assert central_composite(2).info["alpha"] == pytest.approx(np.sqrt(2))
    assert central_composite(3).info["alpha"] == pytest.approx(1.6818, abs=1e-4)


def test_ccd_variants_and_rotatability():
    d = central_composite(2)
    assert d.n_runs == 8
    # rotatable: prediction variance equal at equal radius (corner vs axial point)
    X = model_matrix(np.vstack([d.coded, np.zeros((5, 2))]), expand_model("quadratic", 2))
    minv = np.linalg.inv(X.T @ X)
    r = np.sqrt(2)
    pts = np.array([[r, 0], [1, 1], [0, -r]])
    F = model_matrix(pts, expand_model("quadratic", 2))
    v = np.einsum("ij,jk,ik->i", F, minv, F)
    assert np.allclose(v, v[0])
    assert np.abs(central_composite(3, "ccf").coded).max() == 1.0
    cci = central_composite(3, "cci")
    assert np.abs(cci.coded).max() == pytest.approx(1.0)
    assert np.abs(cci.coded[0, 0]) == pytest.approx(1 / 1.6818, abs=1e-4)


def test_ccd_with_fractional_core():
    d = central_composite(5, fraction_p=1)
    assert d.info["core_resolution"] == 5
    assert d.info["alpha"] == pytest.approx(16 ** 0.25)


def test_box_behnken_three_factors():
    d = box_behnken(3).add_centre_points(3)
    assert d.n_runs == 15
    assert np.all((d.coded == 0).sum(axis=1) >= 1)
    X = model_matrix(d.coded, expand_model("quadratic", 3))
    assert np.linalg.matrix_rank(X) == 10


# --- optimal designs ------------------------------------------------------

def test_d_optimal_recovers_3x3_factorial():
    q = expand_model("quadratic", 2)
    fac = full_factorial(3, 2).coded
    d = optimal_design(2, q, 9, seed=1)
    ref = design_diagnostics(fac, q)["d_efficiency"]
    got = design_diagnostics(d.coded, q)["d_efficiency"]
    assert got >= ref - 1e-9
    assert sorted(map(tuple, d.coded)) == sorted(map(tuple, fac))


def test_d_optimal_linear_picks_corners():
    lin = expand_model("linear", 3)
    d = optimal_design(3, lin, 8, levels=3, seed=3)
    X = model_matrix(d.coded, lin)
    assert np.allclose(X.T @ X, 8 * np.eye(4))  # 2^3 factorial is D-optimal


def test_i_optimal_runs_and_beats_random():
    q = expand_model("quadratic", 2)
    d = optimal_design(2, q, 9, criterion="I", seed=2)
    rng = np.random.default_rng(0)
    cand = full_factorial(3, 2).coded
    W_rows = model_matrix(cand, q)
    W = W_rows.T @ W_rows / len(cand)
    val = d.info["criterion_value"]
    for _ in range(20):
        idx = rng.integers(0, 9, 9)
        X = model_matrix(cand[idx], q)
        if np.linalg.matrix_rank(X) == 6:
            assert val <= np.trace(np.linalg.inv(X.T @ X) @ W) + 1e-12


def test_constraints_filter_candidates():
    fs = FactorSet([Factor("A", 0, 10), Factor("B", 0, 10)])
    d, _ = build_design(fs, {"type": "d_optimal", "model": "linear", "runs": 4, "seed": 1,
                             "constraints": [{"coefficients": {"A": 1, "B": 1}, "rhs": 15}]})
    nat = np.array(fs.to_natural(d.coded), dtype=float)
    assert np.all(nat.sum(axis=1) <= 15 + 1e-9)


def test_singularity_guard():
    with pytest.raises(SingularDesignError, match="singular"):
        optimal_design(2, expand_model("quadratic", 2), 9, levels=2)  # 2 levels cannot fit squares


def test_log_det_matches_det():
    X = model_matrix(full_factorial(3, 2).coded, expand_model("quadratic", 2))
    assert log_det(X) == pytest.approx(np.log(np.linalg.det(X.T @ X)))


# --- diagnostics, run order, registry --------------------------------------

def test_diagnostics_orthogonal_design():
    d = full_factorial(2, 3)
    diag = design_diagnostics(d.coded, expand_model("linear", 3))
    assert diag["d_efficiency"] == pytest.approx(100.0)
    assert diag["condition_number"] == pytest.approx(1.0)
    assert diag["g_efficiency"] == pytest.approx(100.0)


def test_centre_replicate_randomize():
    d = full_factorial(2, 2).add_centre_points(2).replicate(2)
    assert d.n_runs == 12
    before = d.coded.copy()
    d.randomize(seed=5)
    assert sorted(map(tuple, d.coded)) == sorted(map(tuple, before))
    assert not np.array_equal(d.coded, before)
    assert np.array_equal(before[d.std_order - 1], d.coded)
    d2 = full_factorial(2, 2).add_centre_points(2).replicate(2).randomize(seed=5)
    assert np.array_equal(d.coded, d2.coded)


def test_build_design_registry_natural_units():
    fs = FactorSet([Factor("T", 20, 80), Factor("P", 1, 3)])
    d, diag = build_design(fs, {"type": "ccd", "seed": 1})
    assert d.n_runs == 4 + 4 + 3
    nat = np.array(fs.to_natural(d.coded), dtype=float)
    assert nat[:, 0].max() == pytest.approx(50 + 30 * np.sqrt(2))
    assert diag["n_terms"] == 6
    with pytest.raises(DesignError):
        build_design(fs, {"type": "nope"})


def test_constrained_optimal_diagnostics_use_feasible_region():
    fs = FactorSet([Factor("A", 0, 10), Factor("B", 0, 10)])
    d, diag = build_design(fs, {"type": "d_optimal", "model": "quadratic", "runs": 8, "seed": 1,
                                "constraints": [{"coefficients": {"A": 1, "B": 1}, "rhs": 12}]})
    q = expand_model("quadratic", 2)
    grid = full_factorial(3, 2).coded
    feasible = grid[(grid[:, 0] * 5 + 5) + (grid[:, 1] * 5 + 5) <= 12]
    assert diag["g_efficiency"] == pytest.approx(design_diagnostics(d.coded, q, feasible)["g_efficiency"])
    # the infeasible corner (10, 10) would otherwise dominate max prediction variance
    assert diag["g_efficiency"] > 10 * design_diagnostics(d.coded, q, grid)["g_efficiency"]


def test_fedorov_delta_equals_actual_det_ratio():
    from doe.design.optimal import fedorov_delta
    q = expand_model("quadratic", 2)
    F = model_matrix(full_factorial(3, 2).coded, q)
    rng = np.random.default_rng(3)
    idx = np.array([0, 2, 6, 8, 4, 1, 3, 5, 7, 0])
    delta = fedorov_delta(F, idx)
    base = np.linalg.det(F[idx].T @ F[idx])
    for _ in range(15):
        i, j = int(rng.integers(len(idx))), int(rng.integers(len(F)))
        trial = idx.copy()
        trial[i] = j
        assert 1 + delta[i, j] == pytest.approx(np.linalg.det(F[trial].T @ F[trial]) / base, rel=1e-9, abs=1e-12)


def test_ge_constraint_filters_candidates():
    fs = FactorSet([Factor("A", 0, 10), Factor("B", 0, 10)])
    d, _ = build_design(fs, {"type": "d_optimal", "model": "linear", "runs": 4, "seed": 1,
                             "constraints": [{"coefficients": {"A": 1, "B": 1}, "rhs": 10, "type": ">="}]})
    nat = np.array(fs.to_natural(d.coded), dtype=float)
    assert np.all(nat.sum(axis=1) >= 10 - 1e-9)


# --- shipped fractional-factorial generator table ---------------------------

def _shipped_table():
    import json
    from doe.design.factorial import TABLE_PATH
    return json.loads(TABLE_PATH.read_text(encoding="utf-8"))


def test_shipped_table_entries_recompute():
    from doe.design.factorial import word_length_pattern
    table = _shipped_table()
    assert len(table["entries"]) >= 40
    for key, e in table["entries"].items():
        k, p = e["k"], e["p"]
        base = k - p
        assert key == f"{k}-{p}" and e["runs"] == 1 << base
        words = e["words"]
        assert len(words) == p and len(set(words)) == p
        assert all(0 < w < (1 << base) and w.bit_count() >= 2 for w in words)
        wlp = word_length_pattern([w | (1 << (base + j)) for j, w in enumerate(words)], k)
        assert wlp == e["wlp"], key
        assert e["resolution"] == next(i + 1 for i, c in enumerate(wlp) if c)
        assert e["proven"] == (key not in table["not_proven"])
        # resolution IV is attainable for every tabled size (k <= runs / 2)
        if k <= e["runs"] // 2:
            assert e["resolution"] >= 4, key


def test_shipped_table_matches_search_for_small_sizes():
    from doe.design.factorial import search_min_aberration, word_length_pattern
    for key, e in _shipped_table()["entries"].items():
        if e["runs"] > 16 or not e["proven"]:
            continue
        base = e["k"] - e["p"]
        words, verified = search_min_aberration(e["k"], e["p"])
        assert verified
        assert word_length_pattern([w | (1 << (base + j)) for j, w in enumerate(words)], e["k"]) == e["wlp"]


def test_tabled_designs_do_not_search():
    import time
    from doe.design.factorial import min_aberration_generators
    entries = _shipped_table()["entries"]
    # the entry whose offline search took longest: a lookup must not repeat it
    e = max(entries.values(), key=lambda e: e["seconds"])
    assert e["seconds"] > 1.0
    min_aberration_generators.cache_clear()
    t0 = time.monotonic()
    d = fractional_factorial(e["k"], e["p"])
    assert time.monotonic() - t0 < 0.5
    assert d.info["generator_source"] == "table"
    assert d.info["resolution"] == e["resolution"]
    assert d.info["minimum_aberration_verified"] is e["proven"]


def test_untabled_sizes_fall_back_within_limit():
    import time
    from doe.design.factorial import SEARCH_TIME_LIMIT, min_aberration_generators
    table = _shipped_table()["entries"]
    for k, p, runs in ((16, 11, 32), (20, 15, 32)):  # 134 s and > 200 s of unbounded search in review
        assert f"{k}-{p}" not in table
        min_aberration_generators.cache_clear()
        t0 = time.monotonic()
        d = fractional_factorial(k, p)
        assert time.monotonic() - t0 < SEARCH_TIME_LIMIT + 5
        assert d.info["generator_source"] == "search"
        assert d.coded.shape == (runs, k)
        assert d.info["resolution"] >= 3


def test_runtime_search_respects_wall_clock_limit():
    import time
    from doe.design.factorial import search_min_aberration
    t0 = time.monotonic()
    words, verified = search_min_aberration(20, 15, time_limit=0.5)
    assert time.monotonic() - t0 < 5.0
    assert not verified and len(words) == 15
