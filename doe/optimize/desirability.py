"""Per-response goals and desirability.

A goal has a type (``maximize`` / ``minimize`` / ``target``), limits and a
target, a weight and a critical flag:

* maximize: ``low`` (worst acceptable) < ``target`` (fully satisfied)
* minimize: ``target`` < ``high``
* target:   ``low`` < ``target`` < ``high`` (target defaults to the midpoint)

The normalised position ``u`` is 0 at the limit and 1 at the target (two-sided
for ``target``), negative outside the limits; beyond the target of a
maximize/minimize goal it is capped at 1 (no extra reward; our choice).

Distance form (default, ``scheme="distance"``, our choice): inside the limits
``d = shape(u)``; outside, a linear tail ``d = u`` (penalties grow linearly
beyond the limits, so the optimiser still sees a slope there). The
per-response score is ``100 (d - 1)``, i.e. 0 is perfect and -100 is "at the
limit". The total is the weighted arithmetic mean of the scores. A critical
response outside its limits gets a tail 10x as steep (our choice). Shapes (our
choice): ``quadratic`` ``1 - (1 - u)^2``,
``linear`` ``u``, ``exponential`` ``(e^(k u) - 1) / (e^k - 1)`` with k = 2.

Derringer-Suich (``scheme="derringer"``, our extension): ``d = clip(u)^s``
(``s_low``/``s_high`` per side for target goals) and the total is the weighted
geometric mean in [0, 1] (Derringer & Suich 1980).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from doe.limits import finite_float, number_from_text

EXP_K = 2.0
CRITICAL_SLOPE = 10.0


class GoalError(ValueError):
    pass


def _num(v, what: str) -> float:
    """A goal number: an int, a float or a text holding a decimal number (``doe.limits``, our
    choice: 1.5.0 accepted ``"70"``); never a bool, a non-numeric text or a non-finite value."""
    x = number_from_text(v)
    f = finite_float(x) if isinstance(x, (int, float, np.integer, np.floating)) else None
    if f is None:
        raise GoalError(f"{what} must be finite numbers, got {v!r}"[:200])
    return f


def _opt(v):
    return None if v is None else _num(v, "goal limits")


@dataclass
class Goal:
    response: str
    goal: str
    low: float | None = None
    target: float | None = None
    high: float | None = None
    weight: float = 1.0
    critical: bool = False
    shape: str = "quadratic"
    s_low: float = 1.0
    s_high: float = 1.0

    def __post_init__(self) -> None:
        self.low, self.target, self.high = _opt(self.low), _opt(self.target), _opt(self.high)
        g = self.goal
        if g == "maximize":
            if self.low is None or self.target is None or not self.low < self.target:
                raise GoalError(f"{self.response}: maximize needs low < target")
        elif g == "minimize":
            if self.target is None or self.high is None or not self.target < self.high:
                raise GoalError(f"{self.response}: minimize needs target < high")
        elif g == "target":
            if self.low is None or self.high is None or not self.low < self.high:
                raise GoalError(f"{self.response}: target needs low < high")
            if self.target is None:
                self.target = 0.5 * (self.low + self.high)
            if not self.low < self.target < self.high:
                raise GoalError(f"{self.response}: target must lie strictly between low and high")
        else:
            raise GoalError(f"{self.response}: unknown goal {g!r}; use maximize, minimize or target")
        self.weight = _num(self.weight, f"{self.response}: weight")
        if self.weight <= 0:
            raise GoalError(f"{self.response}: weight must be positive")
        for key in ("s_low", "s_high"):
            v = getattr(self, key)
            x = number_from_text(v)
            f = finite_float(x) if isinstance(x, (int, float, np.integer, np.floating)) else None
            if f is None or not f > 0:
                raise GoalError(f"{self.response}: {key} must be a positive number, got {v!r}"[:200])
            setattr(self, key, f)
        if self.shape not in ("quadratic", "linear", "exponential"):
            raise GoalError(f"{self.response}: unknown shape {self.shape!r}")

    @classmethod
    def from_dict(cls, response: str, d: dict) -> "Goal":
        keys = {"goal", "low", "target", "high", "weight", "critical", "shape", "s_low", "s_high"}
        if not isinstance(d, dict):
            raise GoalError(f"{response}: a goal must be an object {{\"goal\": ..., \"low\": ...}}, got {d!r}"[:200])
        unknown = set(d) - keys
        if unknown:
            raise GoalError(f"{response}: unknown goal keys {sorted(unknown)}")
        return cls(response=response, **d)

    def position(self, y: float) -> float:
        L, T, H = self.low, self.target, self.high
        if self.goal == "maximize":
            return min(1.0, (y - L) / (T - L))
        if self.goal == "minimize":
            return min(1.0, (H - y) / (H - T))
        return (y - L) / (T - L) if y <= T else (H - y) / (H - T)

    def outside(self, y: float) -> bool:
        """True if y violates the acceptance limits (used for criticality and MC)."""
        return (self.low is not None and y < self.low) or (self.high is not None and y > self.high)

    def score(self, y: float) -> float:
        u = self.position(y)
        if u < 0:
            d = u * (CRITICAL_SLOPE if self.critical else 1.0)
        elif self.shape == "quadratic":
            d = 1.0 - (1.0 - u) ** 2
        elif self.shape == "linear":
            d = u
        else:
            d = (np.exp(EXP_K * u) - 1.0) / (np.exp(EXP_K) - 1.0)
        return 100.0 * (d - 1.0)

    def derringer(self, y: float) -> float:
        u = min(1.0, max(0.0, self.position(y)))
        s = self.s_low
        if self.goal == "target" and y > self.target:
            s = self.s_high
        return u ** s


def total_desirability(goals: list[Goal], y: dict, scheme: str = "distance") -> tuple[float, dict]:
    """Return (total, per-response value). Higher total is better in both schemes."""
    if scheme == "distance":
        per = {g.response: g.score(y[g.response]) for g in goals}
        w = np.array([g.weight for g in goals])
        total = float(np.dot(w, [per[g.response] for g in goals]) / w.sum())
        return total, per
    if scheme == "derringer":
        per = {g.response: g.derringer(y[g.response]) for g in goals}
        if any(v <= 0 for v in per.values()):
            return 0.0, per
        w = np.array([g.weight for g in goals])
        logs = np.array([np.log(per[g.response]) for g in goals])
        return float(np.exp(np.dot(w, logs) / w.sum())), per
    raise GoalError(f"unknown desirability scheme {scheme!r}; use distance or derringer")
