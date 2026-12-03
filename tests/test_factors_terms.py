import numpy as np
import pytest

from doe.factors import Factor, FactorError, FactorSet
from doe.terms import expand_model, model_matrix, parse_terms, removable_terms, term_name


def test_coding_round_trip():
    f = Factor("T", 20, 80)
    assert f.to_coded([20, 50, 80]).tolist() == [-1, 0, 1]
    assert f.to_natural([-1, 0.5]).tolist() == [20, 65]
    fs = FactorSet([f, Factor("Cat", kind="categorical", levels=("a", "b"))])
    coded = fs.to_coded([[35, "b"], [80, "a"]])
    assert coded.tolist() == [[-0.5, 1.0], [1.0, -1.0]]
    assert fs.to_natural(coded) == [[35.0, "b"], [80.0, "a"]]


def test_bad_factors():
    with pytest.raises(FactorError):
        Factor("x", 1, 1)
    with pytest.raises(FactorError):
        FactorSet([Factor("x"), Factor("x")])
    with pytest.raises(FactorError):
        Factor("c", kind="categorical", levels=("a",))       # a categorical factor needs >= 2 levels
    assert Factor("c", kind="categorical", levels=("a", "b", "c")).n_levels == 3  # k > 2 since 1.5


def test_model_expansion_counts():
    assert len(expand_model("linear", 3)) == 4
    assert len(expand_model("interaction", 3)) == 7
    assert len(expand_model("quadratic", 3)) == 10
    names = ["A", "B"]
    terms = parse_terms(["A", "B", "A*B", "A^2"], names)
    assert [term_name(t, names) for t in terms] == ["1", "A", "B", "A*B", "A^2"]
    X = model_matrix(np.array([[2.0, 3.0]]), terms)
    assert X.tolist() == [[1, 2, 3, 6, 4]]


def test_hierarchy():
    names = ["A", "B"]
    terms = parse_terms(["A", "B", "A*B", "A^2"], names)
    rem = [term_name(t, names) for t in removable_terms(terms)]
    assert rem == ["A*B", "A^2"]  # A and B are required by higher terms
