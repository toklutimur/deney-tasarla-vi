"""Plackett-Burman designs from Hadamard matrices.

Constructions (standard, e.g. Hedayat, Sloane & Stufken 1999, ch. 7):

* Sylvester doubling for N = 8, 16, 32;
* Paley I (q prime, q = 3 mod 4, N = q + 1) for N = 12, 20, 24;
* Paley II (q prime, q = 1 mod 4, N = 2(q + 1)) for N = 28 (q = 13) and 36 (q = 17).

The Hadamard matrix is normalised so its first column is all +1 and that column
is dropped: the remaining N-1 columns are balanced and mutually orthogonal
(X'X = N I), which is checked on every build. Several inequivalent 28-run
Hadamard matrices exist; we provide one (Paley II), our choice.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from doe.design.base import Design, DesignError

PB_SIZES = (8, 12, 16, 20, 24, 28, 32, 36)
_CONSTRUCTION = {8: ("sylvester", 3), 16: ("sylvester", 4), 32: ("sylvester", 5),
                 12: ("paley1", 11), 20: ("paley1", 19), 24: ("paley1", 23),
                 28: ("paley2", 13), 36: ("paley2", 17)}


def _jacobsthal(q: int) -> np.ndarray:
    squares = {(x * x) % q for x in range(1, q)}
    chi = np.array([0] + [1 if a in squares else -1 for a in range(1, q)])
    idx = (np.arange(q)[None, :] - np.arange(q)[:, None]) % q
    return chi[idx]


def _sylvester(m: int) -> np.ndarray:
    h = np.array([[1]])
    for _ in range(m):
        h = np.block([[h, h], [h, -h]])
    return h


def _paley1(q: int) -> np.ndarray:
    Q = _jacobsthal(q)
    n = q + 1
    S = np.zeros((n, n), dtype=int)
    S[0, 1:] = 1
    S[1:, 0] = -1
    S[1:, 1:] = Q
    return np.eye(n, dtype=int) + S


def _paley2(q: int) -> np.ndarray:
    Q = _jacobsthal(q)
    n = q + 1
    C = np.zeros((n, n), dtype=int)
    C[0, 1:] = 1
    C[1:, 0] = 1
    C[1:, 1:] = Q
    a = np.array([[1, 1], [1, -1]])
    b = np.array([[1, -1], [-1, -1]])
    return np.kron(C, a) + np.kron(np.eye(n, dtype=int), b)


@lru_cache(maxsize=None)
def hadamard(n: int) -> np.ndarray:
    if n not in _CONSTRUCTION:
        raise DesignError(f"Plackett-Burman size {n} not available; choose one of {PB_SIZES}")
    kind, arg = _CONSTRUCTION[n]
    h = {"sylvester": _sylvester, "paley1": _paley1, "paley2": _paley2}[kind](arg)
    if not np.array_equal(h @ h.T, n * np.eye(n, dtype=int)):
        raise DesignError(f"internal error: Hadamard construction for N={n} is not orthogonal")
    h = h * h[:, [0]]  # normalise rows: first column all +1
    h.setflags(write=False)
    return h


def plackett_burman(n_factors: int, n_runs: int | None = None) -> Design:
    """Plackett-Burman screening design using the first ``n_factors`` columns."""
    if n_runs is None:
        n_runs = next((n for n in PB_SIZES if n - 1 >= n_factors), None)
        if n_runs is None:
            raise DesignError(f"{n_factors} factors exceed the largest Plackett-Burman size ({PB_SIZES[-1]})")
    if n_factors > n_runs - 1:
        raise DesignError(f"N={n_runs} holds at most {n_runs - 1} factors")
    cols = hadamard(n_runs)[:, 1:].astype(float)
    x = cols[:, :n_factors]
    if not np.allclose(cols.T @ cols, n_runs * np.eye(n_runs - 1)):
        raise DesignError("internal error: PB columns not orthogonal")
    return Design(x, ["factorial"] * n_runs, {"design": "plackett_burman", "N": n_runs})
