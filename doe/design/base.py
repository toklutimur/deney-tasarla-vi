"""Design container: coded matrix, run types, centre points, replicates, run order."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np


class DesignError(ValueError):
    """A design cannot be generated with the given request."""


@dataclass
class Design:
    """A design in coded units (-1..+1 for the factorial range).

    ``run_type`` labels each row (``factorial``, ``axial``, ``centre``,
    ``edge``, ``optimal``, ...). ``std_order`` is the 1-based standard order;
    ``run_order`` is the execution order (identity until randomised).
    """

    coded: np.ndarray
    run_type: list[str]
    info: dict[str, Any] = field(default_factory=dict)
    std_order: np.ndarray | None = None
    run_order: np.ndarray | None = None

    def __post_init__(self) -> None:
        self.coded = np.atleast_2d(np.asarray(self.coded, dtype=float))
        if len(self.run_type) != self.coded.shape[0]:
            raise DesignError("run_type length must match the number of runs")
        n = self.coded.shape[0]
        if self.std_order is None:
            self.std_order = np.arange(1, n + 1)
        if self.run_order is None:
            self.run_order = np.arange(1, n + 1)

    @property
    def n_runs(self) -> int:
        return self.coded.shape[0]

    @property
    def n_factors(self) -> int:
        return self.coded.shape[1]

    def _renumber(self) -> None:
        n = self.n_runs
        self.std_order = np.arange(1, n + 1)
        self.run_order = np.arange(1, n + 1)

    def add_centre_points(self, n: int, categorical=(), centre=None) -> "Design":
        """Append ``n`` centre runs (at coded 0, or at the coded point ``centre`` for the
        continuous factors: a constrained region whose box centre is infeasible).

        A categorical factor has no centre, so its column cycles through its
        levels over the centre runs (2 levels: -1, +1, -1, ...; k levels: level
        1, 2, ..., k, 1, ...; our choice: spreads the centre replicates across
        the levels instead of rejecting the request). ``categorical`` is an
        index list (2 levels each) or ``{index: levels or k}``.
        """
        if n < 0:
            raise DesignError("centre points must be >= 0")
        if n:
            point = np.zeros(self.n_factors) if centre is None else np.asarray(centre, dtype=float)
            rows = np.tile(point, (n, 1))
            for j in categorical:
                codes = np.linspace(-1.0, 1.0, _n_levels(categorical, j))
                rows[:, j] = codes[np.arange(n) % len(codes)]
            self.coded = np.vstack([self.coded, rows])
            self.run_type = self.run_type + ["centre"] * n
            self._renumber()
        self.info["centre_points"] = self.info.get("centre_points", 0) + n
        return self

    def replicate(self, replicates: int) -> "Design":
        """Repeat the whole design ``replicates`` times in total (1 = no change)."""
        if replicates < 1:
            raise DesignError("replicates must be >= 1")
        if replicates > 1:
            self.coded = np.vstack([self.coded] * replicates)
            self.run_type = self.run_type * replicates
            self._renumber()
        self.info["replicates"] = replicates
        return self

    def randomize(self, seed: int | None) -> "Design":
        """Shuffle the execution order (own implementation: a seeded permutation).

        The run order is a uniformly random permutation from numpy's
        ``Generator(MT19937(seed))``; the standard order is kept for reference.
        """
        rng = np.random.Generator(np.random.MT19937(seed))
        perm = rng.permutation(self.n_runs)
        self.coded = self.coded[perm]
        self.run_type = [self.run_type[i] for i in perm]
        self.std_order = self.std_order[perm]
        self.run_order = np.arange(1, self.n_runs + 1)
        self.info["randomized"] = True
        self.info["seed"] = seed
        return self


def _n_levels(categorical, j: int) -> int:
    """Levels of categorical factor ``j``: from ``{index: levels or k}``, else 2."""
    if isinstance(categorical, dict):
        v = categorical[j]
        return int(v) if isinstance(v, (int, np.integer)) else len(v)
    return 2


def grid_levels(n_factors: int, levels: int, categorical=()) -> list[int]:
    """Per-factor grid levels: ``levels`` for continuous, the factor's own number of levels
    for categorical (2 when ``categorical`` is a plain index list)."""
    cat = set(categorical)
    return [_n_levels(categorical, j) if j in cat else levels for j in range(n_factors)]


def full_grid(levels_per_factor: list[int]) -> np.ndarray:
    """Coded full grid, first factor varying fastest (standard/Yates order)."""
    axes = [np.linspace(-1.0, 1.0, L) if L > 1 else np.zeros(1) for L in levels_per_factor]
    mesh = np.meshgrid(*axes[::-1], indexing="ij")
    return np.column_stack([m.ravel() for m in mesh[::-1]])
