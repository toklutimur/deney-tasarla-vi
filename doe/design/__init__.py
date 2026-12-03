"""Design generation: registry of builders with defaults.

``build_design(factors, request)`` turns a request dict into a ``Design``:

```
{"type": "ccd", "variant": "ccc", "alpha": "rotatable", "center_points": 3,
 "replicates": 1, "randomize": true, "seed": 1, "model": "quadratic"}
```

Default centre points per builder are our choice (3 for factorial/RSM
builders, 0 for Plackett-Burman and optimal designs).

``"constraints"`` (natural units, ``doe.constraints``) restrict the region. D- and
I-optimal designs pick only feasible candidates (``doe.design.optimal.region_candidates``);
their centre points stay at the box centre when it is feasible, else they move to the mean
of the feasible candidate set (feasible: the region is convex; our choice). A classical
design (factorial, fraction, Plackett-Burman, CCD, Box-Behnken) cannot move its runs, so it
is built as usual and rejected with a DesignError when any run lies outside a constraint
(it is accepted when the constraints happen to keep every run).

Every request value is type-checked and size-capped (``doe.limits``) before anything is built:
the number of runs (``planned_runs``) and the D/I-optimal candidate set are worked out from the
request first, so an oversized request is a clear DesignError, never a MemoryError or a hang.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

import numpy as np

from doe.design.base import Design, DesignError, full_grid
from doe.design.diagnostics import design_diagnostics
from doe.design.factorial import foldover, fractional_factorial, full_factorial
from doe.constraints import feasible, to_coded
from doe.design.optimal import optimal_design, region_candidates
from doe.design.rsm import box_behnken, central_composite, rotatable_alpha
from doe.design.screening import PB_SIZES, plackett_burman
from doe.factors import FactorSet
from doe.limits import (MAX_CANDIDATES, MAX_CENTER_POINTS, MAX_EXCHANGE_CELLS, MAX_ITER, MAX_REPLICATES,
                        MAX_RUNS, MAX_STARTS, LimitError, check_int, check_list, check_seed, check_text)
from doe.terms import expand_model, has_squares


@dataclass(frozen=True)
class Builder:
    name: str
    build: Callable[[FactorSet, dict], Design]
    default_center_points: int
    default_model: str
    center_points_allowed: bool = True


def _full(fs: FactorSet, r: dict) -> Design:
    levels = r.get("levels", 2)
    cat = fs.qual
    if isinstance(levels, int):
        levels = [len(cat[j]) if j in cat else levels for j in range(len(fs))]
    else:
        levels = list(levels)
        if len(levels) != len(fs):
            raise DesignError(f"levels: {len(levels)} values for {len(fs)} factors")
        bad = [fs[j].name for j in cat if levels[j] != len(cat[j])]
        if bad:
            raise DesignError(f"levels: categorical factors {bad} take exactly their own number of levels")
    return full_factorial(levels)


def _two_level_only(fs: FactorSet, kind: str) -> None:
    """2-level designs (fractions, Plackett-Burman) cannot hold a categorical factor with more
    than 2 levels: reject it instead of silently dropping levels."""
    multi = [f.name for f in fs if f.n_levels > 2]
    if multi:
        raise DesignError(f"{kind} is a 2-level design; categorical factors {multi} have more than 2 levels: "
                          "use full_factorial or d_optimal")


def _frac(fs: FactorSet, r: dict) -> Design:
    if "p" not in r:
        raise DesignError("fractional_factorial needs 'p' (number of generators)")
    _two_level_only(fs, "fractional_factorial")
    return fractional_factorial(len(fs), int(r["p"]), r.get("generators"))


def _pb(fs: FactorSet, r: dict) -> Design:
    _two_level_only(fs, "plackett_burman")
    return plackett_burman(len(fs), r.get("runs"))


def _continuous_only(fs: FactorSet, kind: str) -> None:
    if fs.categorical_indices:
        raise DesignError(f"{kind} needs continuous factors (axial/edge runs have no categorical level); "
                          "use full_factorial, fractional_factorial, plackett_burman or d_optimal")


def _ccd(fs: FactorSet, r: dict) -> Design:
    _continuous_only(fs, "ccd")
    return central_composite(len(fs), r.get("variant", "ccc"), r.get("alpha"), int(r.get("fraction_p", 0)))


def _bbd(fs: FactorSet, r: dict) -> Design:
    _continuous_only(fs, "box_behnken")
    return box_behnken(len(fs))


def _optimal(criterion: str):
    def build(fs: FactorSet, r: dict) -> Design:
        terms = expand_model(r.get("model", "quadratic"), len(fs), fs.names, fs.qual)
        if "runs" not in r:
            raise DesignError("optimal designs need 'runs'")
        cand = r.get("candidates")
        if cand is not None:
            cand = fs.to_coded(cand)
        return optimal_design(
            len(fs), terms, int(r["runs"]), criterion=criterion, candidates=cand,
            levels=r.get("levels"), constraints=to_coded(fs, r.get("constraints")),
            n_starts=int(r.get("starts", 10)), seed=r.get("seed"), max_iter=int(r.get("max_iter", 1000)),
            categorical=fs.qual)
    return build


REGISTRY: dict[str, Builder] = {
    "full_factorial": Builder("full_factorial", _full, 3, "interaction"),
    "fractional_factorial": Builder("fractional_factorial", _frac, 3, "interaction"),
    "plackett_burman": Builder("plackett_burman", _pb, 0, "linear"),
    "ccd": Builder("ccd", _ccd, 3, "quadratic"),
    "box_behnken": Builder("box_behnken", _bbd, 3, "quadratic"),
    "d_optimal": Builder("d_optimal", _optimal("D"), 0, "quadratic"),
    "i_optimal": Builder("i_optimal", _optimal("I"), 0, "quadratic"),
}


def _check(fn, *args):
    try:
        return fn(*args)
    except LimitError as e:
        raise DesignError(str(e)) from None


def _grid_size(fs: FactorSet, r: dict) -> int:
    """Points of the D/I-optimal candidate grid the request asks for (before constraints)."""
    terms = expand_model(r.get("model", "quadratic"), len(fs), fs.names, fs.qual)
    levels = r.get("levels")
    if levels is None:
        levels = 3 if has_squares(terms) else 2
    return math.prod(len(f.levels) if f.kind == "categorical" else levels for f in fs)


def planned_runs(fs: FactorSet, request: dict) -> int:
    """Runs the request will produce, from the request alone (nothing is built), after
    fold-over, centre points and replicates; ``check_request`` must have passed."""
    kind, k, r = request["type"], len(fs), request
    if kind == "full_factorial":
        levels = r.get("levels", 2)
        base = (math.prod(len(f.levels) if f.kind == "categorical" else levels for f in fs)
                if not isinstance(levels, list) else math.prod(levels))
    elif kind == "fractional_factorial":
        base = 2 ** max(0, k - int(r.get("p", 0)))
    elif kind == "plackett_burman":
        base = int(r.get("runs") or k + 1)
    elif kind == "ccd":
        base = 2 ** max(0, k - int(r.get("fraction_p", 0))) + 2 * k
    elif kind == "box_behnken":
        base = 2 * k * (k - 1)
    else:
        base = int(r["runs"]) if "runs" in r else 0
    if r.get("foldover"):
        base *= 2
    cp = int(r.get("center_points", REGISTRY[kind].default_center_points))
    return (base + cp) * int(r.get("replicates", 1))


def check_request(fs: FactorSet, request) -> dict:
    """Types and caps of a design request (``doe.limits``); raises DesignError. Returns a copy
    in which every count and the seed are ints (a number written as text, ``"runs": "14"``, is
    converted: ``doe.limits``, our choice); the caller's dict is not changed."""
    if not isinstance(request, dict):
        raise DesignError(f"design request must be an object {{\"type\": ...}}, got {type(request).__name__}")
    kind = request.get("type")
    if not isinstance(kind, str) or kind not in REGISTRY:
        raise DesignError(f"unknown design type {kind!r}; choose one of {sorted(REGISTRY)}")
    r = dict(request)
    if "center_points" in r:
        r["center_points"] = _check(check_int, r["center_points"], "center_points", 0, MAX_CENTER_POINTS)
    if "replicates" in r:
        r["replicates"] = _check(check_int, r["replicates"], "replicates", 1, MAX_REPLICATES)
    if "seed" in r:
        r["seed"] = _check(check_seed, r.get("seed"), "seed")
    for key in ("p", "fraction_p"):
        if key in r:
            r[key] = _check(check_int, r[key], key, 0)
    if r.get("runs") is not None:
        r["runs"] = _check(check_int, r["runs"], "runs", 1, MAX_RUNS)
    if "starts" in r:
        r["starts"] = _check(check_int, r["starts"], "starts", 1, MAX_STARTS)
    if "max_iter" in r:
        r["max_iter"] = _check(check_int, r["max_iter"], "max_iter", 1, MAX_ITER)
    if "variant" in r:
        _check(check_text, r["variant"], "variant")
    alpha = r.get("alpha")
    if isinstance(alpha, bool) or not (alpha is None or isinstance(alpha, (str, int, float))):
        raise DesignError(f"alpha must be a number, 'rotatable' or 'spherical', got {alpha!r}")
    if r.get("generators") is not None:
        gens = _check(check_list, r["generators"], "generators")
        if not all(isinstance(g, str) for g in gens):
            raise DesignError("generators must be a list of texts such as \"D=ABC\"")
    levels = r.get("levels")
    if levels is not None:
        if isinstance(levels, list):
            if len(levels) != len(fs):
                raise DesignError(f"levels: {len(levels)} values for {len(fs)} factors")
            levels = r["levels"] = [_check(check_int, v, "levels", 2) for v in levels]
        else:
            levels = r["levels"] = _check(check_int, levels, "levels", 2)
    if kind in ("d_optimal", "i_optimal"):
        if isinstance(levels, list):
            raise DesignError("levels of an optimal design is one whole number (grid levels per factor)")
        cand = r.get("candidates")
        if cand is not None:
            n_cand = len(_check(check_list, cand, "candidates"))
        else:
            n_cand = _grid_size(fs, r)
        if n_cand > MAX_CANDIDATES:
            raise DesignError(f"the candidate set has {n_cand} points, more than the largest allowed "
                              f"({MAX_CANDIDATES}); use fewer grid levels or fewer factors")
        if r.get("runs") is not None and int(r["runs"]) * n_cand > MAX_EXCHANGE_CELLS:
            raise DesignError(f"{int(r['runs'])} runs x {n_cand} candidate points is more than the largest "
                              f"exchange allowed ({MAX_EXCHANGE_CELLS}); ask for fewer runs or grid levels")
    runs = planned_runs(fs, r)
    if runs > MAX_RUNS:
        raise DesignError(f"the {kind} design would have {runs} runs, more than the largest allowed "
                          f"({MAX_RUNS}); use fewer factors, a fraction, fewer levels, centre points or "
                          "replicates")
    return r


def build_design(factors: FactorSet, request: dict) -> tuple[Design, dict]:
    """Build, add centre points/replicates/fold-over, randomise, diagnose."""
    request = check_request(factors, request)
    kind = request.get("type")
    b = REGISTRY[kind]
    cons = to_coded(factors, request.get("constraints"))  # validates before any work
    design = b.build(factors, request)
    if request.get("foldover"):
        design = foldover(design)
    cat = factors.qual
    terms = expand_model(request.get("model", b.default_model), len(factors), factors.names, cat)
    region = None
    if kind in ("d_optimal", "i_optimal"):
        cand = request.get("candidates")
        # the exchange's candidate set; G-efficiency over the feasible region only
        region = region_candidates(len(factors), terms, request.get("levels"), cat,
                                   None if cand is None else factors.to_coded(cand), cons)
    centre = None
    if cons and region is not None and not feasible(np.zeros(len(factors)), cons)[0]:
        centre = region.mean(axis=0)
    design.add_centre_points(int(request.get("center_points", b.default_center_points)), cat, centre)
    design.replicate(int(request.get("replicates", 1)))
    if cons:
        bad = int(np.count_nonzero(~feasible(design.coded, cons)))
        if bad:
            raise DesignError(f"{bad} of {design.n_runs} runs of the {kind} design lie outside the constraints; "
                              "only D-optimal and I-optimal designs keep every run inside them")
    diagnostics = design_diagnostics(design.coded, terms, region, cat)
    if request.get("randomize", True):
        design.randomize(request.get("seed"))
    return design, diagnostics


__all__ = [
    "Design", "DesignError", "REGISTRY", "build_design", "full_factorial", "fractional_factorial",
    "plackett_burman", "central_composite", "box_behnken", "optimal_design", "design_diagnostics",
    "rotatable_alpha", "foldover", "full_grid", "PB_SIZES", "check_request", "planned_runs",
]
