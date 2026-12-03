"""Candidate designs for a study objective (the design wizard's comparison table).

``candidate_designs(factors, objective, options)`` builds every candidate design that applies
to the factors with ``build_design`` and returns one comparison row per candidate:

* ``model``            the model the candidate is judged for (the objective's default, or
                       ``options["model"]``)
* ``total_runs``       rows of the built design (centre points and replicates included)
* ``design_runs``      rows that are not centre points
* ``df``               ``df_breakdown`` (model / residual / pure error / lack of fit)
* ``i_optimality``     ``avg_pred_variance`` of ``design_diagnostics`` (the I-criterion)
* ``condition_number`` and ``d_efficiency`` from ``design_diagnostics``
* ``power``            minimum over the non-constant terms of the t-test power (%) for a
                       coefficient of one residual SD at alpha = 0.05 (``coefficient_power``,
                       our definition); None when it cannot be computed (no residual DF)
* ``request``          the exact ``build_design`` request, so the chosen candidate can be
                       rebuilt (CLI ``design``) with the same result.

Candidate sets per objective (which designs a study objective offers and in which order is our
choice, following the usual textbook advice, e.g. Montgomery, Design and Analysis of Experiments;
Box, Hunter & Hunter, Statistics for Experimenters):

* ``screening``         smallest 2-level fraction of resolution IV or more (main effects clear
                        of two-factor interactions; the full factorial when no fraction is),
                        Plackett-Burman, D-optimal; linear model
* ``characterization``  smallest fraction of resolution V or more, full factorial, D-optimal;
                        interaction model
* ``rsm``               CCF, CCC (factorial core: the smallest resolution V fraction from 5
                        factors on), Box-Behnken, D-optimal; quadratic model
* ``robustness``        smallest fraction of resolution III or more, Plackett-Burman; linear model

With a categorical factor of more than 2 levels the 2-level designs (fractions,
Plackett-Burman) are skipped; the full factorial takes every level of such a factor (its run
count is the product of the levels) and stands in for the fraction where one would be offered.

D-optimal candidates use ``n_terms + 3`` runs before centre points (``n_terms`` = model-matrix
columns, a k-level qualitative main effect counts k - 1; our choice), a 3-level
candidate grid for quadratic models (2-level otherwise) and ``options["starts"]`` random
starts (default 4), reduced for big problems so one candidate stays within ``WORK_BUDGET``
(candidates x runs x terms x starts; 8 factors quadratic gets one start). Linear constraints
(``options["constraints"]``, natural units, ``doe.constraints``) go into every request: the
D-optimal candidate keeps its runs inside them, and a classical design with a run outside a
constraint is listed in ``skipped`` with ``build_design``'s reason ("N of M runs ... lie
outside the constraints").

A candidate that does not apply (Box-Behnken with fewer than 3 factors, a CCD with a
categorical factor, a 2-level fraction or Plackett-Burman with a categorical factor of more
than 2 levels, a fraction that is not tabled, a candidate grid above ``MAX_CANDIDATES``
points, more runs than ``doe.limits.MAX_OFFERED_RUNS`` (worked out before the design is built,
so 33 factors do not try a 2^33 CCD core), an engine error) is listed in ``skipped`` with the
reason, never raised. Malformed or oversized ``options`` are a DesignError for the whole call.

Grouping (our choice):

1. ``not_met`` (criteria not met): the model cannot be estimated (singular X'X), residual
   DF below ``options["min_df"]`` (default 1), more runs than ``options["max_runs"]``, or a
   power below ``options["min_power"]`` (%, default 0 = no limit; no power counts as 0).
2. ``recommended``: the first candidate, in the objective's order above, that meets the
   criteria and needs at most twice the runs of the smallest candidate that meets them
   (so a CCD with hundreds of runs is not recommended over a D-optimal with fifty).
3. ``alternative``: every other candidate that meets the criteria.
"""

from __future__ import annotations

import math

import numpy as np

from doe import progress
from doe.constraints import validate
from doe.design import DesignError, build_design, check_request, planned_runs
from doe.design.diagnostics import coefficient_power, df_breakdown
from doe.design.factorial import _table, fractional_factorial, roman
from doe.factors import FactorSet
from doe.limits import (MAX_CENTER_POINTS, MAX_OFFERED_RUNS, MAX_REPLICATES, MAX_STARTS, LimitError, check_int,
                        check_number, check_seed)
from doe.terms import expand_model, n_columns

OBJECTIVES = ("screening", "characterization", "rsm", "robustness")
DEFAULT_MODEL = {"screening": "linear", "characterization": "interaction", "rsm": "quadratic",
                 "robustness": "linear"}
GROUPS = ("recommended", "alternative", "not_met")
MAX_CANDIDATES = 50_000   # candidate grid points for a D-optimal candidate (3^9 = 19683 is fine)
MAX_FULL_RUNS = 128       # largest full factorial offered (2^7)
DOPT_EXTRA_RUNS = 3
POWER_ALPHA = 0.05        # coefficient_power settings for the power column (our choice)
POWER_EFFECT = 1.0
WORK_BUDGET = 2e7         # candidates x runs x terms x starts for one D-optimal candidate


def _fraction_p(k: int, min_resolution: int, table: dict) -> int | None:
    """Largest p (fewest runs) with a 2^(k-p) fraction of resolution >= ``min_resolution`` and
    at least k + 1 runs; only tabled fractions (or tiny ones, at most 4 runs, whose generator
    search is instant). None when no fraction with p >= 1 qualifies."""
    for p in range(k - 1, 0, -1):
        runs = 2 ** (k - p)
        if runs < k + 1:
            continue
        if f"{k}-{p}" not in table and runs > 4:
            continue
        res = fractional_factorial(k, p).info.get("resolution")
        if res is not None and res >= min_resolution:
            return p
    return None


def _requests(fs: FactorSet, objective: str, model: str, opts: dict, table: dict) -> list[tuple[str, str, dict | None, str]]:
    """(key, label, request or None, reason when None) per candidate, in preference order."""
    k = len(fs)
    cat = bool(fs.categorical_indices)
    multi = [f.name for f in fs if f.n_levels > 2]
    multi_reason = f"2-level design; categorical factors {multi} have more than 2 levels"
    n_full = math.prod(f.n_levels if f.kind == "categorical" else 2 for f in fs)
    common = {"model": model, "center_points": opts["center_points"], "replicates": opts["replicates"],
              "randomize": opts["randomize"], "seed": opts["seed"]}
    if opts["constraints"]:
        common["constraints"] = opts["constraints"]
    out: list = []

    def frac(min_res: int, key: str) -> None:
        if multi:
            if n_full <= MAX_FULL_RUNS and key != "frac_fac_v":
                full()
            else:
                out.append((key, f"Frac Fac Res {roman(min_res)}+", None, multi_reason))
            return
        p = _fraction_p(k, min_res, table) if k >= 3 else None
        if p is None:
            if 2 ** k <= MAX_FULL_RUNS and key != "frac_fac_v":
                out.append(("full_fac", "Full Fac (2 levels)", {"type": "full_factorial", "levels": 2, **common}, ""))
            else:
                out.append((key, f"Frac Fac Res {roman(min_res)}+", None,
                            f"no tabled 2-level fraction of resolution {roman(min_res)} or more for {k} factors"))
            return
        res = fractional_factorial(k, p).info["resolution"]
        out.append((key, f"Frac Fac Res {roman(res)}" + ("+" if res >= 5 else ""),
                    {"type": "fractional_factorial", "p": p, **common}, ""))

    def pb() -> None:
        if multi:
            out.append(("pb", "Plackett-Burman", None, multi_reason))
            return
        out.append(("pb", "Plackett-Burman", {"type": "plackett_burman", **common}, ""))

    def full() -> None:
        label = "Full Fac (mixed levels)" if multi else "Full Fac (2 levels)"
        if n_full > MAX_FULL_RUNS:
            out.append(("full_fac", label, None, f"{n_full} runs is more than {MAX_FULL_RUNS}"))
        else:
            out.append(("full_fac", label, {"type": "full_factorial", "levels": 2, **common}, ""))

    def ccd(variant: str) -> None:
        p = _fraction_p(k, 5, table) if k >= 5 else None
        req = {"type": "ccd", "variant": variant, **common}
        if p:
            req["fraction_p"] = p
        out.append((variant, variant.upper(), req, ""))

    def bbd() -> None:
        out.append(("bbd", "BBD", {"type": "box_behnken", **common}, ""))

    def dopt() -> None:
        terms = expand_model(model, k, fs.names, fs.qual)
        levels = 3 if model == "quadratic" else 2
        n_cand = math.prod(f.n_levels if f.kind == "categorical" else levels for f in fs)
        if n_cand > MAX_CANDIDATES:
            out.append(("d_optimal", "D-Optimal", None,
                        f"candidate grid of {n_cand} points is larger than {MAX_CANDIDATES}"))
            return
        p = n_columns(terms, fs.qual)
        runs = p + DOPT_EXTRA_RUNS
        # every exchange step costs ~ candidates x runs x terms: fewer random starts for big
        # problems keep the wizard responsive (8 factors, quadratic: one start, ~2 s)
        starts = max(1, min(opts["starts"], int(WORK_BUDGET // (n_cand * runs * p))))
        req = {"type": "d_optimal", "runs": runs, "starts": starts, "levels": levels, **common}
        out.append(("d_optimal", "D-Optimal", req, ""))

    if objective == "screening":
        frac(4, "frac_fac")
        pb()
        dopt()
    elif objective == "characterization":
        frac(5, "frac_fac_v")
        if not any(key == "full_fac" for key, *_ in out):
            full()
        dopt()
    elif objective == "rsm":
        ccd("ccf")
        ccd("ccc")
        bbd()
        dopt()
    else:
        frac(3, "frac_fac")
        pb()
    if cat:
        out = [(key, label, None if key in ("ccf", "ccc", "bbd") else req,
                "needs continuous factors" if key in ("ccf", "ccc", "bbd") else reason)
               for key, label, req, reason in out]
    return out


def _opt(fn, *args):
    try:
        return fn(*args)
    except LimitError as e:
        raise DesignError(f"options: {e}") from None


def normalise_options(options: dict | None) -> dict:
    """Checked options (types and the ``doe.limits`` caps); raises DesignError."""
    if options is not None and not isinstance(options, dict):
        raise DesignError(f"options must be an object {{...}}, got {type(options).__name__}")
    o = dict(options or {})
    max_runs = o.get("max_runs")
    if max_runs in ("", 0):
        max_runs = None
    model = o.get("model") or None
    if model is not None and not isinstance(model, (str, list)):
        raise DesignError(f"options: model must be a model name or a list of term texts, got {model!r}")
    return {"center_points": _opt(check_int, o.get("center_points", 3), "center_points", 0, MAX_CENTER_POINTS),
            "replicates": max(1, _opt(check_int, o.get("replicates", 1), "replicates", 0, MAX_REPLICATES)),
            "model": model,
            "max_runs": None if max_runs is None else _opt(check_int, max_runs, "max_runs", 1),
            "min_df": _opt(check_int, o.get("min_df", 1), "min_df"),
            "min_power": _opt(check_number, o.get("min_power") or 0.0, "min_power"),
            "seed": _opt(check_seed, o.get("seed", 1), "seed"),
            "starts": _opt(check_int, o.get("starts", 4), "starts", 1, MAX_STARTS),
            "randomize": bool(o.get("randomize", True)), "constraints": o.get("constraints") or []}


def _check_constraints(factors: FactorSet, opts: dict) -> None:
    opts["constraints"] = validate(factors, opts["constraints"])


def candidate_designs(factors: FactorSet, objective: str, options: dict | None = None) -> dict:
    """Comparison of the candidate designs for ``objective`` (see the module docstring)."""
    if objective not in OBJECTIVES:
        raise DesignError(f"unknown objective {objective!r}; choose one of {list(OBJECTIVES)}")
    if len(factors) < 1:
        raise DesignError("at least one factor is needed")
    opts = normalise_options(options)
    _check_constraints(factors, opts)  # malformed constraints are an error, not one skip per design
    model = opts["model"] or DEFAULT_MODEL[objective]
    table = _table()
    rows, skipped = [], []
    requests = _requests(factors, objective, model, opts, table)
    for n_done, (key, label, request, reason) in enumerate(requests):
        progress.step(n_done, len(requests))
        if request is None:
            skipped.append({"key": key, "label": label, "reason": reason})
            continue
        runs = None
        try:
            check_request(factors, request)
            runs = planned_runs(factors, request)
            if runs <= MAX_OFFERED_RUNS:
                # a D-optimal build reports its own starts: map them into this candidate's slice
                with progress.part(n_done, len(requests)):
                    design, diag = build_design(factors, request)
        except (DesignError, ValueError, np.linalg.LinAlgError) as e:
            skipped.append({"key": key, "label": label, "reason": str(e)})
            continue
        if runs > MAX_OFFERED_RUNS:
            skipped.append({"key": key, "label": label,
                            "reason": f"{runs} runs is more than the {MAX_OFFERED_RUNS} runs a candidate may have"})
            continue
        df = df_breakdown(design.coded, diag["n_terms"])
        terms = expand_model(model, len(factors), factors.names, factors.qual)
        mp = coefficient_power(design.coded, terms, POWER_ALPHA, POWER_EFFECT, factors.qual)["min_power"]
        rows.append({
            "key": key, "label": label, "model": model, "request": request,
            "total_runs": int(design.n_runs),
            "design_runs": int(sum(1 for t in design.run_type if t != "centre")),
            "df": df, "i_optimality": diag["avg_pred_variance"], "condition_number": diag["condition_number"],
            "d_efficiency": diag["d_efficiency"], "singular": bool(diag.get("singular")),
            "power": None if not np.isfinite(mp) else float(100.0 * mp),
            "resolution": design.info.get("resolution", design.info.get("core_resolution")),
        })
    _group(rows, opts)
    order = {g: i for i, g in enumerate(GROUPS)}
    rows.sort(key=lambda r: order[r["group"]])  # stable: keeps the preference order inside a group
    recommended = next((r["key"] for r in rows if r["group"] == "recommended"), None)
    return {"objective": objective, "model": model, "options": opts, "candidates": rows, "skipped": skipped,
            "recommended": recommended}


def _group(rows: list[dict], opts: dict) -> None:
    for r in rows:
        why = []
        if r["singular"]:
            why.append("model cannot be estimated (singular)")
        if r["df"]["residual"] < opts["min_df"]:
            why.append(f"residual DF {r['df']['residual']} < {opts['min_df']}")
        if opts["max_runs"] is not None and r["total_runs"] > opts["max_runs"]:
            why.append(f"{r['total_runs']} runs > {opts['max_runs']}")
        if opts["min_power"] > 0 and (r["power"] or 0.0) < opts["min_power"]:
            why.append(f"power {0.0 if r['power'] is None else r['power']:.1f}% < {opts['min_power']:g}%")
        r["group"] = "not_met" if why else "alternative"
        r["not_met"] = why
    met = [r for r in rows if r["group"] == "alternative"]
    if met:
        smallest = min(r["total_runs"] for r in met)
        best = next((r for r in met if r["total_runs"] <= 2 * smallest), None)
        if best is not None:
            best["group"] = "recommended"
