"""Response surface designs: central composite (CCC/CCF/CCI) and Box-Behnken.

CCD (Box & Wilson 1951): factorial core (full 2^k, or 2^(k-p) of resolution V
when ``fraction_p`` is given) plus 2k axial runs at +-alpha.

* ``ccc`` circumscribed: factorial at +-1, axial at +-alpha (alpha > 1, the
  axial runs leave the factor range).
* ``cci`` inscribed: the CCC scaled by 1/alpha so the axial runs sit at +-1.
* ``ccf`` face-centred: alpha = 1.

Default alpha is the rotatable value ``(n_factorial)^(1/4)`` (Box & Hunter
1957), e.g. sqrt(2) for k=2 and 1.682 for k=3 (our choice).

Box-Behnken (Box & Behnken 1960) for k >= 3: for every factor pair a 2^2
factorial with the other factors at 0. For k = 3, 4, 5 this is exactly the
published design; for k >= 6 the original uses balanced incomplete blocks of
3-4 factors with fewer runs, while ours keeps the pair construction (more runs,
still a valid second-order design): our choice.
"""

from __future__ import annotations

from itertools import combinations

import numpy as np

from doe.design.base import Design, DesignError, full_grid
from doe.design.factorial import fractional_factorial


def rotatable_alpha(n_factorial_runs: int) -> float:
    return float(n_factorial_runs) ** 0.25


def central_composite(n_factors: int, variant: str = "ccc", alpha: float | str | None = None,
                      fraction_p: int = 0) -> Design:
    k = n_factors
    if k < 2:
        raise DesignError("a central composite design needs at least 2 factors")
    variant = variant.lower()
    if variant not in ("ccc", "ccf", "cci"):
        raise DesignError(f"unknown CCD variant {variant!r}; use ccc, ccf or cci")
    if fraction_p:
        core_design = fractional_factorial(k, fraction_p)
        core = core_design.coded
        core_info = {"core_generators": core_design.info["generators"],
                     "core_resolution": core_design.info["resolution"]}
    else:
        core = full_grid([2] * k)
        core_info = {}
    if variant == "ccf":
        a = 1.0
    elif alpha is None or alpha == "rotatable":
        a = rotatable_alpha(core.shape[0])
    elif alpha == "spherical":  # sqrt(k), the spherical CCC
        a = float(np.sqrt(k))
    else:
        a = float(alpha)
    if a <= 0:
        raise DesignError("alpha must be positive")
    axial = np.zeros((2 * k, k))
    for i in range(k):
        axial[2 * i, i] = -a
        axial[2 * i + 1, i] = a
    coded = np.vstack([core, axial])
    if variant == "cci":
        coded = coded / a
    run_type = ["factorial"] * core.shape[0] + ["axial"] * (2 * k)
    info = {"design": "central_composite", "variant": variant, "alpha": a, **core_info}
    return Design(coded, run_type, info)


def box_behnken(n_factors: int) -> Design:
    k = n_factors
    if k < 3:
        raise DesignError("Box-Behnken needs at least 3 factors")
    square = full_grid([2, 2])
    rows = []
    for i, j in combinations(range(k), 2):
        block = np.zeros((4, k))
        block[:, i] = square[:, 0]
        block[:, j] = square[:, 1]
        rows.append(block)
    coded = np.vstack(rows)
    return Design(coded, ["edge"] * coded.shape[0], {"design": "box_behnken"})
