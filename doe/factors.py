"""Factors and coded <-> natural unit conversion.

Continuous factors are coded with the standard linear map
``coded = (x - centre) / half_range`` so that ``low -> -1`` and ``high -> +1``
(the standard coding, e.g. Montgomery, Design and Analysis of Experiments).

Categorical (qualitative) factors have k >= 2 named levels. In the design
matrix a categorical factor is one column holding a *position code*: level i
(0-based) of k is coded ``-1 + 2 i / (k - 1)``, so a 2-level factor is -1/+1
as before and a 3-level factor is -1/0/+1. The position code only identifies
the level; it is never used as a number in a model. ``doe.terms.model_matrix``
expands a factor with k > 2 levels into k - 1 sum-to-zero contrast columns
(see there). At most ``MAX_LEVELS`` levels (our choice: bounds input from
untrusted project files; real designs rarely use more than a handful).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

import numpy as np

from doe.limits import finite_float, number_from_text


MAX_LEVELS = 50   # levels of one categorical factor (our choice, see the module docstring)


class FactorError(ValueError):
    """Invalid factor definition or value."""


def level_codes(k: int) -> np.ndarray:
    """Position codes of the k levels of a categorical factor: ``linspace(-1, 1, k)``."""
    return np.linspace(-1.0, 1.0, int(k))


@dataclass(frozen=True)
class Factor:
    name: str
    low: float = -1.0
    high: float = 1.0
    kind: str = "continuous"
    levels: tuple = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not self.name:
            raise FactorError("factor name must be non-empty")
        if self.kind == "continuous":
            if not float(self.high) > float(self.low):
                raise FactorError(f"factor {self.name}: high must be greater than low")
        elif self.kind == "categorical":
            if not 2 <= len(self.levels) <= MAX_LEVELS:
                raise FactorError(
                    f"factor {self.name}: a categorical factor needs 2 to {MAX_LEVELS} levels, "
                    f"got {len(self.levels)}"
                )
            if len({str(v) for v in self.levels}) != len(self.levels):
                raise FactorError(f"factor {self.name}: categorical levels must be distinct")
        else:
            raise FactorError(f"factor {self.name}: unknown kind {self.kind!r}")

    @property
    def centre(self) -> float:
        return 0.5 * (float(self.low) + float(self.high))

    @property
    def half_range(self) -> float:
        return 0.5 * (float(self.high) - float(self.low))

    def to_coded(self, values: Any) -> np.ndarray:
        if self.kind == "categorical":
            arr = np.atleast_1d(np.asarray(values, dtype=object))
            out = np.empty(arr.shape, dtype=float)
            codes = level_codes(len(self.levels))
            for i, v in np.ndenumerate(arr):
                j = self.level_index(v)
                if j is None:
                    raise FactorError(f"factor {self.name}: unknown level {v!r}")
                out[i] = codes[j]
            return out
        x = np.asarray(values, dtype=float)
        return (x - self.centre) / self.half_range

    def to_natural(self, coded: Any) -> np.ndarray:
        c = np.asarray(coded, dtype=float)
        if self.kind == "categorical":
            out = np.empty(c.shape, dtype=object)
            k = len(self.levels)
            codes = level_codes(k)
            for i, v in np.ndenumerate(c):
                j = int(np.rint((v + 1.0) * (k - 1) / 2.0)) if np.isfinite(v) else -1
                if 0 <= j < k and np.isclose(v, codes[j]):
                    out[i] = self.levels[j]
                else:
                    raise FactorError(
                        f"factor {self.name}: coded value {v} is not a categorical level"
                    )
            return out
        return self.centre + c * self.half_range

    @property
    def n_levels(self) -> int:
        return len(self.levels) if self.kind == "categorical" else 0

    def level_index(self, value: Any) -> int | None:
        """0-based index of ``value`` among the levels (compared as given, then as text)."""
        for j, lv in enumerate(self.levels):
            if value == lv:
                return j
        text = str(value)
        for j, lv in enumerate(self.levels):
            if text == str(lv):
                return j
        return None

    def to_dict(self) -> dict:
        d: dict = {"name": self.name, "kind": self.kind}
        if self.kind == "continuous":
            d.update(low=float(self.low), high=float(self.high))
        else:
            d["levels"] = list(self.levels)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Factor":
        if not isinstance(d, dict):
            raise FactorError(f"a factor must be an object {{\"name\": ..., \"low\": ..., \"high\": ...}}, "
                              f"got {d!r}"[:200])
        if "name" not in d:
            raise FactorError("a factor has no 'name'")
        if not isinstance(d["name"], (str, int)) or isinstance(d["name"], bool):
            raise FactorError(f"factor name must be a text, got {d['name']!r}"[:200])
        kind = d.get("kind", "continuous")
        if not isinstance(kind, str):
            raise FactorError(f"factor {d['name']!r}: kind must be a text, got {kind!r}")
        if kind == "categorical":
            levels = d["levels"]
            if not isinstance(levels, (list, tuple)):
                raise FactorError(f"factor {d.get('name')!r}: levels must be a list")
            if len(levels) > MAX_LEVELS:
                raise FactorError(f"factor {d.get('name')!r}: {len(levels)} levels is more than {MAX_LEVELS}")
            return cls(name=d["name"], kind=kind, levels=tuple(levels))
        if "low" not in d or "high" not in d:
            raise FactorError(f"factor {d.get('name')!r}: low and high are required")
        return cls(name=d["name"], low=_limit(d, "low"), high=_limit(d, "high"))


class FactorSet:
    """Ordered collection of factors with matrix-level conversion."""

    def __init__(self, factors: Iterable[Factor]):
        self.factors = list(factors)
        names = [f.name for f in self.factors]
        if len(set(names)) != len(names):
            raise FactorError("factor names must be unique")
        if not self.factors:
            raise FactorError("at least one factor is required")

    def __len__(self) -> int:
        return len(self.factors)

    def __iter__(self):
        return iter(self.factors)

    def __getitem__(self, i):
        return self.factors[i]

    @property
    def names(self) -> list[str]:
        return [f.name for f in self.factors]

    @property
    def categorical_indices(self) -> list[int]:
        return [j for j, f in enumerate(self.factors) if f.kind == "categorical"]

    @property
    def qual(self) -> dict[int, tuple]:
        """Categorical factors as ``{index: levels}``. Every engine function that takes
        ``categorical`` accepts this dict (index-only uses iterate its keys; the model matrix
        and the grids read the number of levels from it)."""
        return {j: tuple(f.levels) for j, f in enumerate(self.factors) if f.kind == "categorical"}

    def index(self, name: str) -> int:
        try:
            return self.names.index(name)
        except ValueError:
            raise FactorError(f"unknown factor {name!r}") from None

    def to_coded(self, natural: Sequence[Sequence[Any]]) -> np.ndarray:
        arr = np.asarray(natural, dtype=object)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        if arr.shape[1] != len(self):
            raise FactorError(f"expected {len(self)} factor columns, got {arr.shape[1]}")
        return np.column_stack([f.to_coded(arr[:, j]) for j, f in enumerate(self.factors)])

    def to_natural(self, coded: np.ndarray) -> list[list[Any]]:
        c = np.atleast_2d(np.asarray(coded, dtype=float))
        cols = [f.to_natural(c[:, j]) for j, f in enumerate(self.factors)]
        return [[_py(cols[j][i]) for j in range(len(self))] for i in range(c.shape[0])]

    def to_dicts(self) -> list[dict]:
        return [f.to_dict() for f in self.factors]

    @classmethod
    def from_dicts(cls, items: Sequence[dict]) -> "FactorSet":
        if not isinstance(items, (list, tuple)):
            raise FactorError(f"factors must be a list of factor objects, got {type(items).__name__}")
        return cls(Factor.from_dict(d) for d in items)


def _limit(d: dict, key: str) -> float:
    """A factor's low/high: a finite number, or a text holding a decimal number (older configs;
    the same rule as every other config number, ``doe.limits.number_from_text``); never null,
    a list, a bool or 'nan'/'inf'."""
    v = d[key]
    x = number_from_text(v)
    f = finite_float(x) if isinstance(x, (int, float)) else None
    if f is None:
        raise FactorError(f"factor {d.get('name')!r}: {key} must be a number, got {v!r}"[:200])
    return f


def _py(v: Any) -> Any:
    if isinstance(v, np.generic):
        return v.item()
    return v
