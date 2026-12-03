"""Monte Carlo probability of failure at a set point.

Random numbers: ``numpy.random.Generator(MT19937(seed))`` (Mersenne Twister,
our choice). Per-factor distributions, in natural units:

* ``fixed``                      always the set point (default for unlisted factors)
* ``uniform``  {low, high}       on [low, high]
* ``normal``   {sd}              mean = set point
* ``triangular`` {low, high}     mode = set point

``uniform`` and ``triangular`` also accept ``{half_width: w}`` meaning
[set point - w, set point + w], since the optimum is unknown when the
config is written.

Each simulated point is predicted by every response model; residual noise
``s_res * t(df_res)`` is added per response when ``residual_noise`` is on and
the model has residual degrees of freedom (Student-t with the model df, our
choice). Failure = any response outside its acceptance limits [low, high] (either
may be open). Default n = 10 000 (our choice), at most ``doe.limits.MAX_MC_N``; n, the
seed and the distributions are type-checked (a MonteCarloError). The standard error is
``sqrt(p (1 - p) / n)``. Correlated factors, the analytic path and the
design-space hypercube search are not in v1.

Constraints (``constraints``: coded ``(a, b)`` pairs from ``doe.constraints.to_coded``):
the factor distributions are sampled as without constraints, and a sample outside any
constraint counts as a failure (our choice: a run there is outside the allowed region,
whatever the model predicts; dropping such samples would hide that a set point on the
boundary puts about half of the real runs outside it). The fraction of such samples is
reported as ``outside_constraints``; without constraints the key is absent and every
number is unchanged.
"""

from __future__ import annotations

import numpy as np

from doe.constraints import feasible
from doe.factors import FactorSet
from doe.limits import MAX_MC_N, LimitError, check_int, check_object, check_seed


class MonteCarloError(ValueError):
    pass


def _limits(dist: dict, centre: float) -> tuple[float, float]:
    if "half_width" in dist:
        w = float(dist["half_width"])
        return centre - w, centre + w
    if "low" not in dist or "high" not in dist:
        raise MonteCarloError(f"{dist.get('type')}: give low/high or half_width")
    return float(dist["low"]), float(dist["high"])


def _sample(rng, dist: dict, centre: float, n: int) -> np.ndarray:
    kind = dist.get("type", "fixed")
    if kind == "fixed":
        return np.full(n, centre)
    if kind == "uniform":
        lo, hi = _limits(dist, centre)
        return np.full(n, lo) if lo == hi else rng.uniform(lo, hi, n)
    if kind == "normal":
        sd = float(dist["sd"])
        return np.full(n, centre) if sd == 0 else rng.normal(centre, sd, n)
    if kind == "triangular":
        lo, hi = _limits(dist, centre)
        if not lo <= centre <= hi:
            raise MonteCarloError("triangular: the set point (mode) must lie in [low, high]")
        return np.full(n, centre) if lo == hi else rng.triangular(lo, centre, hi, n)
    raise MonteCarloError(f"unknown distribution {kind!r}; use fixed, uniform, normal or triangular")


def probability_of_failure(models: dict, specs: dict, factors: FactorSet, setpoint_natural,
                           distributions: dict | None = None, n: int = 10_000, seed: int | None = None,
                           residual_noise: bool = True, constraints=None) -> dict:
    """``specs``: response -> {"low": .., "high": ..}; models need ``predict``,
    ``s_residual`` and ``df_residual``."""
    try:
        n = check_int(n, "monte_carlo n", 1, MAX_MC_N)
        seed = check_seed(seed, "monte_carlo seed")
        distributions = check_object(distributions, "monte_carlo distributions")
        for name, dist in distributions.items():
            check_object(dist, f"distribution of {name!r}", optional=False)
    except LimitError as e:
        raise MonteCarloError(str(e)) from None
    unknown = set(distributions or {}) - set(factors.names)
    if unknown:
        raise MonteCarloError(f"distributions for unknown factors {sorted(unknown)}")
    rng = np.random.Generator(np.random.MT19937(seed))
    sp = list(setpoint_natural)
    if len(sp) != len(factors):
        raise MonteCarloError(f"set point has {len(sp)} values, expected {len(factors)}")
    cols = []
    for j, f in enumerate(factors):
        dist = (distributions or {}).get(f.name, {"type": "fixed"})
        if f.kind == "categorical":
            # a categorical factor (any number of levels) has no spread: it stays at its level
            if dist.get("type", "fixed") != "fixed":
                raise MonteCarloError(f"categorical factor {f.name} only supports a fixed distribution")
            cols.append(np.full(n, float(np.atleast_1d(f.to_coded(sp[j]))[0])))
        else:
            cols.append(f.to_coded(_sample(rng, dist, float(sp[j]), n)))
    coded = np.column_stack(cols)
    fail = np.zeros(n, dtype=bool)
    per = {}
    for name, spec in specs.items():
        if name not in models:
            raise MonteCarloError(f"no model for response {name!r}")
        m = models[name]
        y = m.predict(coded)
        df, s = m.df_residual, m.s_residual
        if residual_noise and df > 0 and np.isfinite(s):
            y = y + s * rng.standard_t(df, n)
        bad = np.zeros(n, dtype=bool)
        if spec.get("low") is not None:
            bad |= y < float(spec["low"])
        if spec.get("high") is not None:
            bad |= y > float(spec["high"])
        per[name] = float(bad.mean())
        fail |= bad
    out = {}
    if constraints:
        outside = ~feasible(coded, constraints)
        out["outside_constraints"] = float(outside.mean())
        fail |= outside
    p = float(fail.mean())
    return {"probability_of_failure": p, "standard_error": float(np.sqrt(p * (1 - p) / n)), "n": n,
            "seed": seed, "per_response": per, "residual_noise": residual_noise, **out}
