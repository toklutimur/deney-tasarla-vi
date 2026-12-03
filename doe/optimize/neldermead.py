"""Nelder-Mead simplex in the Numerical Recipes ``amoeba`` form (Nelder & Mead 1965).

Minimises ``f``. Coefficients: reflection 1, expansion 2, contraction 0.5,
shrink 0.5 toward the best vertex. Stop test
``rtol = 2 |f_hi - f_lo| / (|f_hi| + |f_lo| + 1e-10) < ftol`` but never before
31 evaluations and never after 5000 (our choice). ``ftol`` defaults to 1e-10
(our choice).

Start simplex: the start point plus one vertex per free
coordinate, moved by ``start_range`` times that coordinate's box width
(``start_range`` = 0.2 is our choice), stepping inward if it would leave the box.

Box bounds: ``clip`` projects every trial point into the box before it is
evaluated (default, our choice); ``penalty`` evaluates f at the projected
point plus ``1e4 * |x - clip(x)|^2``.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from doe import progress

MIN_EVALS = 31
MAX_EVALS = 5000
TINY = 1e-10
PENALTY = 1e4


@dataclass
class NMResult:
    x: np.ndarray
    fun: float
    n_evals: int
    converged: bool


def nelder_mead(f, x0, lower=None, upper=None, ftol: float = 1e-10, max_evals: int = MAX_EVALS,
                start_range: float = 0.2, bounds: str = "clip") -> NMResult:
    x0 = np.asarray(x0, dtype=float)
    n = x0.size
    lo = np.full(n, -np.inf) if lower is None else np.asarray(lower, dtype=float)
    hi = np.full(n, np.inf) if upper is None else np.asarray(upper, dtype=float)
    if bounds not in ("clip", "penalty"):
        raise ValueError("bounds must be 'clip' or 'penalty'")
    count = [0]

    def project(x):
        return np.minimum(np.maximum(x, lo), hi)

    def evaluate(x):
        count[0] += 1
        xc = project(x)
        v = float(f(xc))
        if bounds == "penalty":
            v += PENALTY * float(np.sum((x - xc) ** 2))
        return v

    width = np.where(np.isfinite(hi - lo), hi - lo, 1.0)
    p = np.tile(project(x0), (n + 1, 1))
    for j in range(n):
        step = start_range * width[j]
        p[j + 1, j] = p[0, j] + step if p[0, j] + step <= hi[j] else p[0, j] - step
    if bounds == "clip":
        p = project(p)
    y = np.array([evaluate(v) for v in p])

    def amotry(ihi, fac):
        psum = p.sum(axis=0)
        fac1 = (1.0 - fac) / n
        fac2 = fac1 - fac
        ptry = psum * fac1 - p[ihi] * fac2
        if bounds == "clip":
            ptry = project(ptry)
        ytry = evaluate(ptry)
        if ytry < y[ihi]:
            y[ihi] = ytry
            p[ihi] = ptry
        return ytry

    converged = False
    while True:
        progress.tick()
        order = np.argsort(y)
        ilo, ihi = order[0], order[-1]
        inhi = order[-2] if n > 0 else ihi
        rtol = 2.0 * abs(y[ihi] - y[ilo]) / (abs(y[ihi]) + abs(y[ilo]) + TINY)
        if count[0] >= MIN_EVALS and rtol < ftol:
            converged = True
            break
        if count[0] >= max_evals:
            break
        ytry = amotry(ihi, -1.0)
        if ytry <= y[ilo]:
            amotry(ihi, 2.0)
        elif ytry >= y[inhi]:
            ysave = y[ihi]
            ytry = amotry(ihi, 0.5)
            if ytry >= ysave:
                for i in range(n + 1):
                    if i != ilo:
                        p[i] = 0.5 * (p[i] + p[ilo])
                        if bounds == "clip":
                            p[i] = project(p[i])
                        y[i] = evaluate(p[i])
    best = int(np.argmin(y))
    return NMResult(project(p[best]), float(y[best]), count[0], converged)
