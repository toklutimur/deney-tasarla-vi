"""Singularity guard of a constrained D-optimal design (QA cycle 2, D12).

The guard (min eigenvalue of X'X >= 1e-17, condition <= 1e5) is applied to the coding of the full
factor ranges (``doe.design.optimal``, our choice). A region that is a
small part of the box (A + B <= 3 on [0, 10]^2) has a candidate set of full rank for a quadratic
model that still fails the guard: that case now says so (narrow the factor ranges), instead of
the 'some model terms inestimable' text, which stays for a region that really leaves a term
inestimable. Narrowing the ranges as the message suggests gives a design."""

import numpy as np
import pytest

from doe.design import build_design
from doe.design.diagnostics import SingularDesignError, information_ok
from doe.design.optimal import REGION_SMALL_MESSAGE, region_candidates
from doe.factors import FactorSet
from doe.terms import expand_model, model_matrix
from doe_gui.texts import error_message


def _fs(hi):
    return FactorSet.from_dicts([{"name": n, "low": 0, "high": hi} for n in ("A", "B")])


def _request(rhs, coef=None):
    return {"type": "d_optimal", "model": "quadratic", "runs": 11, "center_points": 0, "seed": 1, "starts": 2,
            "constraints": [{"coefficients": coef or {"A": 1, "B": 1}, "type": "<=", "rhs": rhs}]}


def test_small_region_has_full_rank_but_fails_the_full_box_guard():
    terms = expand_model("quadratic", 2, ["A", "B"])
    cand = region_candidates(2, terms, constraints=[(np.array([1.0, 1.0]), -1.4)])   # A + B <= 3 coded
    F = model_matrix(cand, terms)
    assert np.linalg.matrix_rank(F) == 6 and not information_ok(F)


def test_small_region_message_says_narrow_the_ranges():
    with pytest.raises(SingularDesignError) as e:
        build_design(_fs(10), _request(3))
    assert str(e.value) == REGION_SMALL_MESSAGE
    tr = error_message(e.value)
    assert tr.startswith("Kısıtlı bölge, faktör aralıklarına göre bu model için çok küçük") and "daraltın" in tr


def test_narrowed_ranges_give_a_feasible_design():
    design, diag = build_design(_fs(3), _request(3))
    natural = np.asarray(_fs(3).to_natural(design.coded), dtype=float)
    assert design.n_runs == 11 and np.all(natural.sum(axis=1) <= 3 + 1e-9)
    assert diag["condition_number"] ** 2 <= 1e5   # cond(X'X) = cond(X)^2 passes the guard


def test_inestimable_region_keeps_its_own_message():
    with pytest.raises(SingularDesignError) as e:
        build_design(_fs(10), _request(0, {"A": 1}))   # A <= 0: A has no effect to estimate
    assert "cannot support this model" in str(e.value) and "too small" not in str(e.value)
