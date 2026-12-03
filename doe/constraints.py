"""Linear constraints on the experimental region.

A constraint is a linear inequality over quantitative factors in natural (uncoded) units::

    {"coefficients": {"Temperature": 1, "Time": 2}, "type": "<=", "rhs": 100}

meaning ``1 * Temperature + 2 * Time <= 100``; ``type`` is ``"<="`` (default) or ``">="``.
A factor missing from ``coefficients`` has coefficient 0. The data model is our choice:

* only quantitative factors may carry a coefficient (a qualitative factor has no numeric value);
* at most ``MAX_CONSTRAINTS`` constraints; coefficients and limits are finite numbers; every
  constraint has at least one non-zero coefficient; a constraint that no point inside the factor
  ranges can meet is rejected (checked per constraint: the box minimum of its left side);
* a point is feasible when every constraint holds within ``TOL`` (relative to the limit's size
  in coded units), so points written with 12 significant digits stay feasible;
* strict operators do not exist: the region is closed (a continuous region gives the same
  optimum and the same designs either way).

``to_coded`` turns the constraints into ``(a, b)`` pairs with ``a . x <= b`` in coded units
(the form ``doe.design`` and ``doe.optimize`` use). ``vertices`` lists the corners of the
constrained region (D-optimal candidates), ``violation`` measures how far a point is outside it
(the GUI's shading of the infeasible part of a plot).

Equality constraints (``=``) are not part of the model, our choice: linear constraints on
process factors bound a region (with a penalty outside it in the optimiser), and an exact linear
dependence belongs to *mixture* designs (Cornell, Experiments with Mixtures), which ``doe`` does
not implement. An equality between process factors leaves a region with no
volume, on which the columns of a model with a constant and the constrained factors are linearly
dependent (``X'X`` is singular for every design): no design or fit could use it.
"""

from __future__ import annotations


import numpy as np

from doe.factors import FactorSet
from doe.limits import finite_float

MAX_CONSTRAINTS = 20   # our choice: far above any real study, bounds untrusted input
TOL = 1e-9
KEYS = ("coefficients", "type", "rhs")
TYPES = ("<=", ">=")
EQUALITY = ("=", "==")   # rejected with their own message (module docstring)


class ConstraintError(ValueError):
    """Malformed constraint input (message is English; the GUI translates it)."""


def _number(v, where: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float, np.integer, np.floating)):
        raise ConstraintError(f"{where} must be a number, got {v!r}")
    x = finite_float(v)
    if x is None:
        raise ConstraintError(f"{where} must be finite, got {v!r}"[:200])
    return x


def validate(fs: FactorSet, items) -> list[dict]:
    """Checked, normalised copy of ``items`` (``[]`` for None); raises ConstraintError."""
    if items is None:
        return []
    if not isinstance(items, list):
        raise ConstraintError("constraints: expected a list of {coefficients, type, rhs} objects")
    if len(items) > MAX_CONSTRAINTS:
        raise ConstraintError(f"constraints: {len(items)} given, at most {MAX_CONSTRAINTS} allowed")
    out = []
    for i, c in enumerate(items, 1):
        where = f"constraint {i}"
        if not isinstance(c, dict):
            raise ConstraintError(f"{where}: expected an object")
        extra = sorted(str(k) for k in c if k not in KEYS)
        if extra:
            raise ConstraintError(f"{where}: unknown keys {extra}; use {list(KEYS)}")
        coefs = c.get("coefficients")
        if not isinstance(coefs, dict) or not coefs:
            raise ConstraintError(f"{where}: 'coefficients' must be a non-empty object {{factor: number}}")
        clean = {}
        for name, a in coefs.items():
            if name not in fs.names:
                raise ConstraintError(f"{where}: {name!r} is not a factor")
            if fs[fs.index(name)].kind == "categorical":
                raise ConstraintError(f"{where}: {name!r} is qualitative; constraints take quantitative "
                                      "factors only")
            clean[name] = _number(a, f"{where}: coefficient of {name!r}")
        if not any(v != 0.0 for v in clean.values()):
            raise ConstraintError(f"{where}: every coefficient is 0")
        kind = c.get("type", "<=")
        if kind in EQUALITY:
            raise ConstraintError(f"{where}: equality constraints ('=') are not supported: the region would have "
                                  "no volume and no model could be estimated on it (module docstring); hold the "
                                  "factor fixed, or give a '<=' and a '>=' constraint a small distance apart")
        if kind not in TYPES:
            raise ConstraintError(f"{where}: 'type' must be '<=' or '>=', got {kind!r}")
        if "rhs" not in c:
            raise ConstraintError(f"{where}: 'rhs' (the limit) is missing")
        d = {"coefficients": clean, "type": kind, "rhs": _number(c["rhs"], f"{where}: 'rhs'")}
        a, b = _coded_one(fs, d)
        if -np.abs(a).sum() > b + TOL * (1.0 + abs(b)):
            raise ConstraintError(f"{where}: no point inside the factor ranges satisfies it")
        out.append(d)
    return out


def _coded_one(fs: FactorSet, c: dict) -> tuple[np.ndarray, float]:
    a = np.zeros(len(fs))
    b = float(c["rhs"])
    sign = -1.0 if c.get("type", "<=") == ">=" else 1.0
    for name, coef in c["coefficients"].items():
        j = fs.index(name)
        a[j] += sign * coef * fs[j].half_range
        b -= coef * fs[j].centre
    return a, sign * b


def to_coded(fs: FactorSet, items) -> list[tuple[np.ndarray, float]]:
    """Validated natural-unit constraints -> coded ``(a, b)`` pairs with ``a . x <= b``."""
    return [_coded_one(fs, c) for c in validate(fs, items)]


def matrices(constraints, n: int) -> tuple[np.ndarray, np.ndarray]:
    """``(A, b)`` arrays of coded pairs (shapes ``(m, n)``, ``(m,)``; m may be 0)."""
    if not constraints:
        return np.zeros((0, n)), np.zeros(0)
    return (np.array([np.asarray(a, dtype=float) for a, _ in constraints]),
            np.array([float(b) for _, b in constraints]))


def feasible(X, constraints) -> np.ndarray:
    """Boolean per row of coded ``X``: every coded constraint holds within ``TOL``."""
    X = np.atleast_2d(np.asarray(X, dtype=float))
    keep = np.ones(X.shape[0], dtype=bool)
    for a, b in constraints or []:
        keep &= X @ np.asarray(a, dtype=float) <= float(b) + TOL * (1.0 + abs(float(b)))
    return keep


POOL_MAX = 20_000   # grid points tried when looking for an interior point (our choice)
POOL_RANDOM = 4096  # plus this many seeded uniform points


def interior_point(A: np.ndarray, b: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> np.ndarray | None:
    """A point of ``{lo <= x <= hi, A x <= b}`` well inside it, or None when none was found.

    Our choice (no LP solver in ``doe/``): the box centre when it satisfies every row with
    slack, else the mean of the feasible points of a regular grid over the box (as many levels
    per factor as keep it under ``POOL_MAX`` points, at least the corners) plus ``POOL_RANDOM``
    uniform points from ``MT19937(0)``. The region is convex, so the mean is feasible; it lies
    in the interior unless the region has none (then it is still a feasible point).
    """
    lo, hi = np.asarray(lo, dtype=float), np.asarray(hi, dtype=float)
    n = lo.size
    centre = 0.5 * (lo + hi)
    if n == 0:
        return centre if np.all(b >= -TOL) else None
    if np.all(A @ centre < b - TOL * (1.0 + np.abs(b))):
        return centre
    levels = 2
    while (levels + 1) ** n <= POOL_MAX and levels < 9:
        levels += 1
    if levels ** n <= POOL_MAX:
        axes = [np.linspace(lo[j], hi[j], levels) for j in range(n)]
        grid = np.array(np.meshgrid(*axes, indexing="ij")).reshape(n, -1).T
    else:
        grid = np.empty((0, n))
    rng = np.random.Generator(np.random.MT19937(0))
    pool = np.vstack([grid, lo + (hi - lo) * rng.random((POOL_RANDOM, n)), centre])
    ok = np.all(pool @ A.T <= b + TOL * (1.0 + np.abs(b)), axis=1)
    if not ok.any():
        return None
    return pool[ok].mean(axis=0)


def retraction(c: np.ndarray, A: np.ndarray, b: np.ndarray, lo: np.ndarray, hi: np.ndarray):
    """Radial retraction onto the feasible region along the ray from the interior point ``c``:
    ``z -> c + t (z - c)`` with the largest ``t`` in [0, 1] that keeps every row (box included)
    satisfied. Identity on feasible points, continuous, one matrix product per call (our choice:
    cheaper than a Euclidean projection inside every Nelder-Mead evaluation)."""
    c = np.asarray(c, dtype=float)
    lo, hi = np.asarray(lo, dtype=float), np.asarray(hi, dtype=float)
    G = np.vstack([A, np.eye(c.size), -np.eye(c.size)])
    h = np.concatenate([b, hi, -lo])
    slack = np.maximum(h - G @ c, 0.0)

    def retract(z) -> np.ndarray:
        d = np.asarray(z, dtype=float) - c
        s = G @ d
        pos = s > 0.0
        t = 1.0
        if pos.any():
            t = min(1.0, float(np.min(slack[pos] / s[pos])))
        return np.minimum(np.maximum(c + t * d, lo), hi)

    return retract


def lhs_value(c: dict, natural: dict) -> float:
    """Left side ``sum(a_f * x_f)`` of a constraint at a natural-unit point (name -> value)."""
    return float(sum(float(a) * float(natural[name]) for name, a in c["coefficients"].items()))


def violation(X, constraints) -> np.ndarray:
    """Per row of coded ``X``: the largest ``a . x - b - TOL (1 + |b|)`` over the coded
    constraints, so ``violation(X, c) > 0`` exactly where ``feasible(X, c)`` is False. A
    continuous field (linear in ``x`` per constraint): a plot can draw the edge of the region at
    level 0 as a straight line instead of a staircase of grid cells. ``-inf`` without
    constraints."""
    X = np.atleast_2d(np.asarray(X, dtype=float))
    out = np.full(X.shape[0], -np.inf)
    for a, b in constraints or []:
        b = float(b)
        out = np.maximum(out, X @ np.asarray(a, dtype=float) - b - TOL * (1.0 + abs(b)))
    return out


MAX_VERTEX_TRIALS = 400_000   # point candidates (rows) ``vertices`` builds at most (our choice)
MAX_VERTEX_SYSTEMS = 10_000   # (constraint set, free set) pairs it solves at most (our choice)
_VERTEX_COND = 1e12           # a set of planes this ill-conditioned does not meet in one point


def vertex_trials(m: int, n: int, min_active: int = 0) -> int:
    """Number of point candidates ``vertices`` solves for ``m`` constraints in ``n`` dimensions:
    sum over s of C(m, s) C(n, s) 2^(n - s), s = ``min_active`` .. min(m, n)."""
    from math import comb

    return sum(comb(m, s) * comb(n, s) * 2 ** (n - s) for s in range(max(min_active, 0), min(m, n) + 1))


def vertex_systems(m: int, n: int, min_active: int = 0) -> int:
    """Number of (constraint set, free coordinate set) pairs ``vertices`` loops over, one
    ``cond`` + ``solve`` each: sum over s of C(m, s) C(n, s), s = ``min_active`` .. min(m, n)."""
    from math import comb

    return sum(comb(m, s) * comb(n, s) for s in range(max(min_active, 0), min(m, n) + 1))


def vertices_fit(m: int, n: int, min_active: int = 0, max_trials: int = MAX_VERTEX_TRIALS,
                 max_systems: int = MAX_VERTEX_SYSTEMS) -> bool:
    """Whether ``vertices`` enumerates (True) or returns nothing because of its caps (False)."""
    return n > 0 and vertex_trials(m, n, min_active) <= max_trials and vertex_systems(m, n, min_active) <= max_systems


def vertices(A, b, min_active: int = 0, max_trials: int = MAX_VERTEX_TRIALS,
             max_systems: int = MAX_VERTEX_SYSTEMS) -> np.ndarray:
    """Vertices of the polytope ``{x in [-1, 1]^n : A x <= b}`` (coded units), as rows.

    A vertex is a feasible point where ``n`` linearly independent planes meet: ``s`` constraint
    planes ``a_k . x = b_k`` and ``n - s`` box faces ``x_j = +-1``. Every choice of ``s``
    constraints, ``s`` free coordinates and signs of the fixed ones is solved (one ``s x s``
    system per choice, every sign pattern at once); a solution inside the box (within 1e-9) that
    meets every constraint (``feasible``) is a vertex. Only vertices with at least ``min_active``
    constraint planes among the ``n`` are listed (``min_active = 0``: also the feasible box
    corners). Duplicates (a degenerate vertex lies on more than ``n`` planes) are removed at 12
    decimals; the order is by ``s``, then constraint set, free set and sign pattern.

    The candidate set of a constrained D-optimal design holds the "extreme vertices" of the
    region (Snee & Marquardt 1974); the enumeration and its cap are our choice:
    when it would build more than ``max_trials`` candidate rows (``vertex_trials``) or loop over
    more than ``max_systems`` (constraint set, free set) pairs (``vertex_systems``; each costs a
    condition number and a solve in Python, about 0.1 ms: 10 000 pairs is about 1 s) the result is
    empty and the caller keeps its other candidates (``vertices_fit`` tells the two cases apart).
    Examples at the default caps (two or more active planes): 2-3 factors take any 20 constraints,
    4 factors 19, 5 factors 13, 6 factors 10, 8 factors 7, 10 factors 5; 6 factors with 17 constraints (100 844 pairs) get none.
    Every pair is a ``doe.progress.tick`` checkpoint, so a GUI run can be cancelled inside it.
    """
    from itertools import combinations, product

    A = np.asarray(A, dtype=float)
    if A.ndim != 2:
        raise ValueError("vertices: A must be an (m, n) matrix")
    b = np.asarray(b, dtype=float).ravel()
    m, n = A.shape
    if not vertices_fit(m, n, min_active, max_trials, max_systems):
        return np.zeros((0, n))
    from doe import progress

    cons = list(zip(A, b))
    seen: set = set()
    out = []
    for s in range(max(min_active, 0), min(m, n) + 1):
        signs = np.array(list(product((-1.0, 1.0), repeat=n - s)), dtype=float).reshape(2 ** (n - s), n - s)
        for S in combinations(range(m), s):
            AS, bS = A[list(S)], b[list(S)]
            for J in combinations(range(n), s):
                progress.tick()
                K = [j for j in range(n) if j not in J]
                X = np.zeros((signs.shape[0], n))
                X[:, K] = signs
                if s:
                    M = AS[:, list(J)]
                    if np.linalg.cond(M) > _VERTEX_COND:
                        continue
                    rhs = bS[None, :] - signs @ AS[:, K].T
                    X[:, list(J)] = np.linalg.solve(M, rhs.T).T
                inside = np.all(np.abs(X) <= 1.0 + 1e-9, axis=1)
                X = np.clip(X[inside], -1.0, 1.0)
                for x in X[feasible(X, cons)]:
                    key = tuple(np.round(x, 12) + 0.0)
                    if key not in seen:
                        seen.add(key)
                        out.append(x)
    return np.array(out) if out else np.zeros((0, n))


__all__ = ["ConstraintError", "MAX_CONSTRAINTS", "TOL", "validate", "to_coded", "matrices", "feasible",
           "interior_point", "retraction", "lhs_value", "violation", "vertices", "vertex_trials",
           "vertex_systems", "vertices_fit", "MAX_VERTEX_TRIALS", "MAX_VERTEX_SYSTEMS"]
