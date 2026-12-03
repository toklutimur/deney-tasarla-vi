"""Regression engines: MLR via SVD and PLS via NIPALS (Wold et al. 1984).

MLR solves least squares through the SVD of the model matrix, which also
gives the unscaled covariance (X'X)^-1, the hat diagonal (leverage), the rank
and the condition number s_max/s_min.

PLS works on the non-constant model columns, centred and scaled to unit
variance, with Y centred and scaled likewise. Per component:

    u = first Y column
    repeat: w = X'u / |X'u|;  t = X w;  c = Y't / t't;  u = Y c / c'c
    until |t_new - t_old| / |t_new| <= 1e-10 or 500 iterations

Convergence is tested on t (our choice: with one Y the u vector changes scale
between passes while t does not). With one Y the loop stops after the first
pass (NIPALS is exact there). The iteration cap of 500 is our choice. A
component is refused when ``|X'u| / (|u| |X|) < 1e-6 / sqrt(N)`` (our guard
and normalisation). Coefficients: B = W* C' with W* = W (P'W)^-1, mapped back to
the coded-unit model including the constant.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

NIPALS_TOL = 1e-10
NIPALS_MAX_ITER = 500


class FitError(ValueError):
    pass


@dataclass
class MLRResult:
    coef: np.ndarray
    xtx_inv: np.ndarray
    leverage: np.ndarray
    rank: int
    condition_number: float
    row_basis: np.ndarray | None = None   # orthonormal basis of the row space (kept right singular vectors)

    def estimable(self, Xv: np.ndarray, tol: float = 1e-7) -> np.ndarray:
        """Per row of ``Xv``: True when ``x'b`` is estimable from the fitted data, i.e. the row
        lies in the row space of the model matrix (Searle 1971, ch. 5). Outside it the
        least-squares prediction is not unique: the minimum-norm solution gives a number that
        depends on the coding of the factors. Relative tolerance ``tol`` (our choice)."""
        Xv = np.atleast_2d(np.asarray(Xv, dtype=float))
        if self.row_basis is None or self.rank == Xv.shape[1]:
            return np.ones(Xv.shape[0], dtype=bool)
        V = self.row_basis
        rest = Xv - (Xv @ V.T) @ V
        size = np.maximum(np.linalg.norm(Xv, axis=1), 1e-300)
        return np.linalg.norm(rest, axis=1) <= tol * size


def fit_mlr(X: np.ndarray, y: np.ndarray, rcond: float = 1e-12) -> MLRResult:
    u, s, vt = np.linalg.svd(X, full_matrices=False)
    keep = s > rcond * s.max()
    rank = int(keep.sum())
    u, s, vt = u[:, keep], s[keep], vt[keep]
    uy = u.T @ y
    coef = vt.T @ (uy / (s if uy.ndim == 1 else s[:, None]))
    xtx_inv = (vt.T / s**2) @ vt
    leverage = np.sum(u**2, axis=1)
    cond = float(s.max() / s.min()) if rank == X.shape[1] else float("inf")
    return MLRResult(coef, xtx_inv, leverage, rank, cond, vt)


@dataclass
class PLSResult:
    coef: np.ndarray          # (p_total, M) including the constant row 0
    W: np.ndarray             # (K, A)
    P: np.ndarray
    C: np.ndarray             # (M, A)
    T: np.ndarray             # (N, A)
    U: np.ndarray
    Wstar: np.ndarray
    n_iter: list
    n_components: int


def nipals(X: np.ndarray, Y: np.ndarray, n_components: int, tol: float = NIPALS_TOL,
           max_iter: int = NIPALS_MAX_ITER, stop_on_exhaustion: bool = True):
    """NIPALS PLS on pre-scaled X (N x K) and Y (N x M). Returns W, P, C, T, U, iters.

    When the guard trips after at least one component and ``stop_on_exhaustion``
    is set, fewer than ``n_components`` components are returned.
    """
    X = np.array(X, dtype=float)
    Y = np.array(Y, dtype=float)
    N, K = X.shape
    M = Y.shape[1]
    norm_x0 = np.linalg.norm(X)
    W, P, C, T, U, iters = [], [], [], [], [], []
    for a in range(n_components):
        u = Y[:, 0].copy()
        t_old = None
        it = 0
        for it in range(1, max_iter + 1):
            xu = X.T @ u
            nu = np.linalg.norm(u)
            if not np.isfinite(xu).all() or nu == 0 or norm_x0 == 0 or (
                    np.linalg.norm(xu) / (nu * norm_x0) < 1e-6 / np.sqrt(N)):
                if a > 0 and stop_on_exhaustion:
                    # Residual Y is orthogonal to X: further components add
                    # nothing (for one Y the fit already equals MLR).
                    t = None
                    break
                raise FitError(f"PLS component {a + 1}: no X variation left that correlates with Y")
            w = xu / np.linalg.norm(xu)
            t = X @ w
            c = Y.T @ t / (t @ t)
            u = Y @ c / (c @ c)
            if M < 2:
                break
            if t_old is not None and np.linalg.norm(t - t_old) <= tol * np.linalg.norm(t):
                break
            t_old = t
        if t is None:
            break
        p = X.T @ t / (t @ t)
        X = X - np.outer(t, p)
        Y = Y - np.outer(t, c)
        W.append(w); P.append(p); C.append(c); T.append(t); U.append(u); iters.append(it)
    st = lambda v: np.column_stack(v) if v else np.empty((0, 0))
    return st(W), st(P), st(C), st(T), st(U), iters


def _scale(A: np.ndarray):
    mean = A.mean(axis=0)
    sd = A.std(axis=0, ddof=1) if A.shape[0] > 1 else np.ones(A.shape[1])
    sd = np.where(sd > 1e-12, sd, 1.0)
    return mean, sd


def fit_pls(X: np.ndarray, Y: np.ndarray, n_components: int) -> PLSResult:
    """PLS on a model matrix whose column 0 is the constant."""
    Y = np.atleast_2d(np.asarray(Y, dtype=float).T).T
    if X.shape[1] < 2 or not np.allclose(X[:, 0], 1.0):
        # PLS centres the data, which is the constant term; without a
        # constant column there is no consistent mapping back.
        raise FitError("PLS needs the constant as the first model term and at least one other term")
    Xv = X[:, 1:]
    xm, xs = _scale(Xv)
    ym, ys = _scale(Y)
    Xs = (Xv - xm) / xs
    Ys = (Y - ym) / ys
    W, P, C, T, U, iters = nipals(Xs, Ys, n_components)
    Wstar = W @ np.linalg.inv(P.T @ W)
    B = Wstar @ C.T                              # scaled coefficients (K, M)
    b = B * ys[None, :] / xs[:, None]
    b0 = ym - xm @ b
    coef = np.vstack([b0[None, :], b])
    return PLSResult(coef, W, P, C, T, U, Wstar, iters, W.shape[1])


def vip(res: PLSResult) -> np.ndarray:
    """Variable importance in projection (Wold), over all Y columns."""
    K, A = res.W.shape
    ss = np.sum(res.C**2, axis=0) * np.sum(res.T**2, axis=0)       # (A,)
    wn = res.W / np.linalg.norm(res.W, axis=0, keepdims=True)
    return np.sqrt(K * (wn**2 @ ss) / ss.sum())
