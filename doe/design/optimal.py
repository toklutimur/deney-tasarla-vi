"""D-optimal and I-optimal designs by best-improvement point exchange.

Algorithm (Fedorov 1972):

1. Candidate set: a full coded grid (default 3 levels per factor when the model
   has squared terms, else 2) or a user-supplied coded set, filtered by linear
   constraints ``a . x <= b`` (``doe.constraints``). A constrained region is described by
   its extreme vertices (Snee & Marquardt 1974); our choice (``region_candidates``): the feasible grid
   points plus, for a grid (not a user set), the points where a constraint plane
   cuts a grid line (one coordinate moved from a grid point until one constraint
   is active, kept when inside [-1, 1] and feasible). These include every vertex
   of the region with at most one constraint active, so a cut corner of the box
   is still covered. The vertices where two or more constraint planes meet (with box faces
   making up the rest of the ``n`` planes; ``doe.constraints.vertices``, ``vertex_points``)
   are added too, crossed with the qualitative level combinations, so every corner of the
   feasible polytope is a candidate; duplicates are dropped and
   the set never grows beyond ``MAX_CANDIDATES``. When that set cannot
   estimate the model (a cut that leaves few grid points: A + B <= 8 on [0, 10]^2 keeps only
   three corners of the 2-level grid, too few for A*B), the grid is refined to 3, 5 and then 9
   levels per quantitative factor (our choice; finer grids put points on the edges and inside
   the cut region) until the feasible set supports the model, at most ``MAX_CANDIDATES``
   points. A region that still cannot estimate the model (A <= 0 on [0, 10] leaves only
   A = 0, so A has no effect to estimate) is a SingularDesignError that says so. Without
   constraints, or when the first set already supports the model, nothing changes.
   The singularity guard (step 2) works on the coding of the full factor ranges (our choice:
   abort when the information matrix is singular, min eigenvalue < 1e-17 or cond > 1e5, with
   diagnostics computed from the coded matrix), not on a coding relative to the constrained
   region. A region that is a small part of the box can
   therefore have a candidate set of full rank that still fails the guard (A + B <= 3 on
   [0, 10]^2 for a quadratic model); that case gets its own message
   (``REGION_SMALL_MESSAGE``: narrow the factor ranges), separate from a region that leaves a
   term inestimable.
2. Start: ``n_runs`` candidates drawn at random *with replacement* (exact
   designs may replicate points), redrawn until the information matrix passes
   the singularity guard (min eigenvalue of X'X >= 1e-17 and
   max/min <= 1e5). After 200 failed draws a clear error is raised.
3. Exchange: every iteration evaluates all (design row, candidate) pairs and
   applies only the best swap, and only if its relative gain is at least 0.1 %.
   * D: det ratio of a swap = 1 + Delta(x_i, x_j) with Fedorov's delta
     ``d(x_j) - d(x_i) - d(x_i) d(x_j) + d(x_i, x_j)^2``; accept iff
     ``Delta >= 0.001``.
   * I: average prediction variance ``trace((X'X)^-1 W)`` with ``W`` the
     moment matrix of the candidate set (the region approximation is our
     choice); accept iff ``0.001 * new <= old - new`` (our choice).
4. ``n_starts`` random restarts from ``Generator(MT19937(seed))``; the best
   criterion wins. log det is always computed from the SVD.
"""

from __future__ import annotations

import math
import threading

import numpy as np

from doe import progress
from doe.design.base import Design, DesignError, full_grid, grid_levels
from doe.design.diagnostics import (
    SINGULAR_MESSAGE,
    SingularDesignError,
    information_ok,
    inverse_information,
    log_det,
)
from doe.constraints import feasible, vertices, vertices_fit
from doe.limits import MAX_CANDIDATES
from doe.terms import has_squares, model_matrix

REL_GAIN = 1e-3
MAX_START_DRAWS = 200


def candidate_grid(n_factors: int, terms, levels: int | None = None, categorical=()) -> np.ndarray:
    """Coded grid; a categorical factor only takes its own level codes (``categorical``: index
    list for 2-level factors, or ``{index: levels or k}``)."""
    if levels is None:
        levels = 3 if has_squares(terms) else 2
    return full_grid(grid_levels(n_factors, levels, categorical))


def apply_constraints(candidates: np.ndarray, constraints) -> np.ndarray:
    """Keep rows with ``a . x <= b`` for every ``(a, b)`` (coded units)."""
    if not constraints:
        return candidates
    return candidates[feasible(candidates, constraints)]


MAX_BOUNDARY_TRIALS = 400_000   # grid points x non-zero coefficients tried (our choice)


def boundary_points(grid: np.ndarray, constraints) -> np.ndarray:
    """Points where a constraint plane cuts a line of ``grid`` (see the module docstring), that
    are feasible, inside [-1, 1] and not grid points; first-seen order. Empty when the work
    would exceed ``MAX_BOUNDARY_TRIALS``."""
    n = grid.shape[1]
    nnz = sum(int(np.count_nonzero(np.asarray(a))) for a, _ in constraints or [])
    if not constraints or grid.shape[0] * nnz > MAX_BOUNDARY_TRIALS:
        return np.zeros((0, n))
    seen = {tuple(np.round(g, 12)) for g in grid}
    out = []
    for a, b in constraints:
        a = np.asarray(a, dtype=float)
        gap = float(b) - grid @ a
        for j in np.flatnonzero(a):
            X = grid.copy()
            X[:, j] += gap / a[j]
            ok = (np.abs(gap) > 1e-12) & (np.abs(X[:, j]) <= 1.0 + 1e-12)
            X = X[ok]
            X[:, j] = np.clip(X[:, j], -1.0, 1.0)
            for x in X[feasible(X, constraints)]:
                key = tuple(np.round(x, 12))
                if key not in seen:
                    seen.add(key)
                    out.append(x)
    return np.array(out) if out else np.zeros((0, n))


REFINED_LEVELS = (3, 5, 9)   # finer grids tried for a constrained region (module docstring)
REGION_SINGULAR_MESSAGE = (
    "the constrained region cannot support this model: even a {levels}-level candidate grid inside the "
    "constraints leaves some model terms inestimable; choose a simpler model or loosen the constraints"
)


REGION_SMALL_MESSAGE = (
    "the constrained region is too small relative to the factor ranges for this model: its candidate "
    "points can estimate every term, but the information matrix is too ill-conditioned (condition number "
    "above 1e5 in the coding of the full factor ranges); narrow the factor ranges (low/high) towards the "
    "constrained region, or choose a simpler model"
)


_VERTEX_CACHE: dict = {}       # (n_quant, A bytes, b bytes) -> vertex rows (private; callers get copies)
_VERTEX_CACHE_MAX = 16
_VERTEX_LOCK = threading.Lock()


def region_vertices(constraints, n_factors: int, categorical=()):
    """``(V, quant)``: the vertices with at least two active constraint planes over the
    quantitative columns ``quant`` (``doe.constraints.vertices``, ``min_active=2``), or
    ``(None, quant)`` when the enumeration is over its caps (``vertices_fit``). They depend on the
    constraints only, not on the grid, so they are computed once and kept in a small cache: the
    refinement grids of one request and the D/I-optimal requests of a design comparison share
    them. Fewer than two constraints: an empty array."""
    cat = sorted(set(categorical))
    quant = [j for j in range(n_factors) if j not in cat]
    if not constraints or len(constraints) < 2:
        return np.zeros((0, len(quant))), quant
    A = np.array([np.asarray(a, dtype=float)[quant] for a, _ in constraints]).reshape(len(constraints), len(quant))
    b = np.array([float(b) for _, b in constraints])
    if not vertices_fit(A.shape[0], A.shape[1], 2):
        return None, quant
    key = (len(quant), A.tobytes(), b.tobytes())
    with _VERTEX_LOCK:
        V = _VERTEX_CACHE.get(key)
    if V is None:
        V = vertices(A, b, min_active=2)
        with _VERTEX_LOCK:
            if len(_VERTEX_CACHE) >= _VERTEX_CACHE_MAX:
                _VERTEX_CACHE.pop(next(iter(_VERTEX_CACHE)))
            _VERTEX_CACHE[key] = V
    return V.copy(), quant   # a copy: no caller can change the cached array


def vertex_points(grid: np.ndarray, constraints, categorical=(), region=None) -> np.ndarray:
    """Vertices of the constrained region where at least two constraint planes meet
    (``region_vertices``; pass its result as ``region`` to reuse it), crossed with every level
    combination of the qualitative factors found in ``grid``; points already in ``grid`` are left
    out. Empty with fewer than two constraints or when the enumeration is over its caps."""
    n = grid.shape[1]
    V, quant = region if region is not None else region_vertices(constraints, n, categorical)
    if V is None or V.shape[0] == 0:
        return np.zeros((0, n))
    cat = [j for j in range(n) if j not in quant]
    cat_rows = np.unique(grid[:, cat], axis=0) if cat else np.zeros((1, 0))
    out = np.zeros((V.shape[0] * cat_rows.shape[0], n))
    out[:, quant] = np.tile(V, (cat_rows.shape[0], 1))
    if cat:
        out[:, cat] = np.repeat(cat_rows, V.shape[0], axis=0)
    seen = {tuple(np.round(g, 12) + 0.0) for g in grid}
    keep = [i for i, x in enumerate(out) if tuple(np.round(x, 12) + 0.0) not in seen]
    return out[keep]


def _feasible_grid(grid: np.ndarray, constraints, categorical=(), region=None, stats=None) -> np.ndarray:
    """Feasible grid points + cut points + vertices (at most ``MAX_CANDIDATES`` in all). ``stats``
    (a dict) receives ``vertices_added`` and ``vertices_dropped`` (vertices left out at the cap)."""
    kept = apply_constraints(grid, constraints)
    extra = boundary_points(grid, constraints)
    parts = [kept] + ([extra] if extra.shape[0] else [])
    verts = vertex_points(grid, constraints, categorical, region)
    added = dropped = 0
    if verts.shape[0]:
        seen = {tuple(np.round(x, 12) + 0.0) for x in extra}
        verts = verts[[tuple(np.round(x, 12) + 0.0) not in seen for x in verts]]
        room = max(MAX_CANDIDATES - kept.shape[0] - extra.shape[0], 0)
        if room:
            parts.append(verts[:room])
        added = min(room, verts.shape[0])
        dropped = verts.shape[0] - added
    if stats is not None:
        stats.update(vertices_added=int(added), vertices_dropped=int(dropped))
    return np.vstack(parts) if len(parts) > 1 else kept


def _supports(cand: np.ndarray, terms, categorical) -> bool:
    return cand.shape[0] > 0 and information_ok(model_matrix(cand, terms, categorical))


def region_candidates(n_factors: int, terms, levels=None, categorical=(), candidates=None,
                      constraints=None, stats: dict | None = None) -> np.ndarray:
    """The candidate set of an optimal design: the grid (or the user's coded ``candidates``)
    filtered by ``constraints``, a grid also extended by ``boundary_points`` and the region's
    vertices and refined while the feasible set cannot estimate the model (module docstring).
    With constraints on a grid, ``stats`` (a dict) receives ``vertices_added``,
    ``vertices_dropped`` (left out at ``MAX_CANDIDATES``) and ``vertices_skipped`` (True when
    the vertex enumeration was over its caps and no vertex was added)."""
    cand = candidate_grid(n_factors, terms, levels, categorical) if candidates is None else np.atleast_2d(
        np.asarray(candidates, dtype=float))
    if cand.shape[1] != n_factors:
        raise DesignError(f"candidate set has {cand.shape[1]} columns, expected {n_factors}")
    if not constraints:
        return cand
    if candidates is not None:
        return apply_constraints(cand, constraints)
    region = region_vertices(constraints, n_factors, categorical)
    info = {}
    kept = _feasible_grid(cand, constraints, categorical, region, info)
    base = levels if levels is not None else (3 if has_squares(terms) else 2)
    for finer in REFINED_LEVELS:
        if finer <= base:
            continue
        if _supports(kept, terms, categorical):
            break
        if math.prod(grid_levels(n_factors, finer, categorical)) > MAX_CANDIDATES:
            break
        kept = _feasible_grid(candidate_grid(n_factors, terms, finer, categorical), constraints, categorical,
                              region, info)
    if stats is not None:
        stats.update(info, vertices_skipped=region[0] is None)
    return kept


def _finest(n_factors: int, terms, levels, categorical) -> int:
    """Grid levels ``region_candidates`` ends with when no refinement supports the model."""
    used = levels if levels is not None else (3 if has_squares(terms) else 2)
    for finer in REFINED_LEVELS:
        if finer > used and math.prod(grid_levels(n_factors, finer, categorical)) <= MAX_CANDIDATES:
            used = finer
    return used


def _random_start(rng, F, n_runs):
    for _ in range(MAX_START_DRAWS):
        idx = rng.integers(0, F.shape[0], size=n_runs)
        if information_ok(F[idx]):
            return idx
    raise SingularDesignError(SINGULAR_MESSAGE)


def fedorov_delta(F: np.ndarray, idx: np.ndarray) -> np.ndarray:
    """Delta[i, j] with det(X'X after swapping run i for candidate j) = det * (1 + Delta)."""
    minv = inverse_information(F[idx])
    FM = F @ minv
    dC = np.einsum("ij,ij->i", FM, F)
    dD = dC[idx]
    cross = FM[idx] @ F.T
    return dC[None, :] - dD[:, None] - dD[:, None] * dC[None, :] + cross**2


def _exchange_d(F, idx, max_iter):
    it = 0
    for it in range(1, max_iter + 1):
        progress.tick()
        delta = fedorov_delta(F, idx)
        i, j = np.unravel_index(np.argmax(delta), delta.shape)
        if delta[i, j] < REL_GAIN:
            return idx, it, True
        idx = idx.copy()
        idx[i] = j
    return idx, it, False


def _i_value(X, W):
    return float(np.trace(inverse_information(X) @ W))


def _exchange_i(F, W, idx, max_iter):
    it = 0
    current = _i_value(F[idx], W)
    for it in range(1, max_iter + 1):
        X = F[idx]
        minv = inverse_information(X)
        best = (np.inf, -1, -1)
        for i in range(X.shape[0]):
            progress.tick()
            x = X[i]
            mx = minv @ x
            d = float(x @ mx)
            if 1.0 - d < 1e-10:
                continue  # removing this run alone makes X'X singular
            A = minv + np.outer(mx, mx) / (1.0 - d)
            G = F @ A
            num = np.einsum("ij,ij->i", G @ W, G)
            den = 1.0 + np.einsum("ij,ij->i", G, F)
            vals = np.trace(A @ W) - num / den
            j = int(np.argmin(vals))
            if vals[j] < best[0]:
                best = (float(vals[j]), i, j)
        new, i, j = best
        if i < 0 or not (REL_GAIN * new <= current - new):
            return idx, it, True
        trial = idx.copy()
        trial[i] = j
        if not information_ok(F[trial]):
            return idx, it, True
        idx, current = trial, _i_value(F[trial], W)
    return idx, it, False


def optimal_design(
    n_factors: int,
    terms,
    n_runs: int,
    criterion: str = "D",
    candidates: np.ndarray | None = None,
    levels: int | None = None,
    constraints=None,
    n_starts: int = 10,
    seed: int | None = None,
    max_iter: int = 1000,
    categorical=(),
) -> Design:
    criterion = criterion.upper()
    if criterion not in ("D", "I"):
        raise DesignError("criterion must be 'D' or 'I'")
    stats: dict = {}
    cand = region_candidates(n_factors, terms, levels, categorical, candidates, constraints, stats)
    if cand.shape[0] == 0:
        raise DesignError("the constraints remove every candidate point")
    F = model_matrix(cand, terms, categorical)
    p = F.shape[1]
    if n_runs < p:
        raise DesignError(f"{n_runs} runs cannot support {p} model terms")
    if not information_ok(F):
        if constraints and candidates is None:
            if np.linalg.matrix_rank(F) == p:
                # every term is estimable, but only badly: the guard is on the coding of the full
                # factor ranges, and the region is a small part of that box
                raise SingularDesignError(REGION_SMALL_MESSAGE)
            raise SingularDesignError(REGION_SINGULAR_MESSAGE.format(
                levels=_finest(n_factors, terms, levels, categorical)))
        raise SingularDesignError(SINGULAR_MESSAGE)
    W = F.T @ F / F.shape[0]
    rng = np.random.Generator(np.random.MT19937(seed))
    starts = []
    best = None
    for s in range(n_starts):
        progress.step(s, n_starts)
        idx0 = _random_start(rng, F, n_runs)
        if criterion == "D":
            idx, iters, conv = _exchange_d(F, idx0, max_iter)
            value = log_det(F[idx])
            better = best is None or value > best[0]
        else:
            idx, iters, conv = _exchange_i(F, W, idx0, max_iter)
            value = _i_value(F[idx], W)
            better = best is None or value < best[0]
        starts.append({"start": s, "criterion": value, "iterations": iters, "converged": conv})
        if better:
            best = (value, idx)
    idx = np.sort(best[1])
    info = {
        "design": f"{criterion}-optimal",
        "criterion": criterion,
        "criterion_value": best[0],
        "log_det": log_det(F[idx]),
        "n_candidates": int(cand.shape[0]),
        "n_starts": n_starts,
        "seed": seed,
        "starts": starts,
    }
    if stats:   # constrained grid only: unconstrained designs keep their info unchanged
        info["vertices"] = stats
    return Design(cand[idx], ["optimal"] * n_runs, info)
