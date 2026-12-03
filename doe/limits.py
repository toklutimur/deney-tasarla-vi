"""Size limits and type checks for requests that come from files (CLI configs, project files).

One source of truth for the caps: the engine enforces them (``doe.design.build_design``,
``doe.design.select``, ``doe.optimize.montecarlo``), and the GUI spin boxes take their ranges
from here (``tests/test_limits.py`` checks that they agree). Every cap is our choice: far above a
real study, low enough that a typo (``"center_points": 1000000000``) is a clear error instead of
an out-of-memory crash or an hour-long hang.

* ``MAX_RUNS``: runs of one design after fold-over, centre points and replicates. The size is
  worked out *before* anything is built, so a 2^40 full factorial or a 40-factor CCD is rejected
  at once (numpy cannot even build an array of more than 32 dimensions).
* ``MAX_CENTER_POINTS``, ``MAX_REPLICATES``: the GUI's design wizard ranges.
* ``MAX_CANDIDATES``: candidate points of a D/I-optimal design (the grid, or a user set), and
  ``MAX_EXCHANGE_CELLS``: runs x candidates, the size of one Fedorov exchange step.
* ``MAX_STARTS``, ``MAX_ITER``: random starts and iterations of the point exchange.
* ``MAX_MC_N``: Monte Carlo samples (the GUI's Optimizasyon range).
* ``MAX_OFFERED_RUNS``: the design comparison (``doe.design.select``, the wizard's 'Tasarım seç')
  does not offer a candidate with more runs (a 12-factor CCF without a tabled fraction needs
  4123); it is listed as skipped with the reason.

Numbers written as text (``"cv_groups": "5"``, ``"low": "70"``): our choice is to accept a text
that holds a plain decimal number (``"5"``, ``" 2.5 "``, ``"-1e3"``), because 1.5.0 converted such
texts with ``int()``/``float()`` and configs written by hand or by spreadsheets contain them. A
whole number must be integral (``"1.5"`` is not a count). A bool, a text that is not a decimal
number (``"abc"``, ``"1_000"``, ``"0x10"``) and a non-finite value (``"nan"``, ``"inf"``) are
rejected. ``check_int``/``check_number`` return the converted value, and callers use it.
"""

from __future__ import annotations

import math
import re

MAX_RUNS = 10_000
MAX_CENTER_POINTS = 20
MAX_REPLICATES = 10
MAX_CANDIDATES = 100_000
MAX_EXCHANGE_CELLS = 20_000_000
MAX_STARTS = 100
MAX_ITER = 10_000
MAX_MC_N = 1_000_000
MAX_OFFERED_RUNS = 1_000


class LimitError(ValueError):
    """A request value of the wrong type or beyond its cap (message is English)."""


# a plain decimal number in a text: digits, an optional point, an optional exponent (no '_',
# no hex, no 'nan'/'inf', which float() would accept)
_DECIMAL = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", re.ASCII)


def number_from_text(v):
    """``v`` unchanged unless it is a text holding a plain decimal number (module docstring),
    which is returned as a float; anything else is returned as given for the caller to reject."""
    if isinstance(v, str) and len(v) <= 100 and _DECIMAL.fullmatch(v.strip()):
        return float(v.strip())
    return v


def finite_float(x) -> float | None:
    """``x`` (an int or float, numpy scalars too; never a bool) as a finite float, else None.
    An int beyond float range (JSON allows 1e400 written out as digits) is None instead of an
    OverflowError that would escape as an internal error (QA3)."""
    if isinstance(x, bool):
        return None
    try:
        f = float(x)
    except (TypeError, ValueError, OverflowError):
        return None
    return f if math.isfinite(f) else None


def check_int(v, where: str, lo: int | None = None, hi: int | None = None) -> int:
    """``v`` as an int: an int, an integral float (JSON may write 3.0) or a text holding an
    integral decimal number (module docstring), never a bool; within ``lo``..``hi`` when given."""
    x = number_from_text(v)
    if isinstance(x, bool) or not isinstance(x, (int, float)) or (isinstance(x, float)
                                                                 and not (math.isfinite(x) and x.is_integer())):
        raise LimitError(f"{where} must be a whole number, got {v!r}")
    n = int(x)
    if lo is not None and n < lo:
        raise LimitError(f"{where} must be at least {lo}, got {n}")
    if hi is not None and n > hi:
        raise LimitError(f"{where}: {n} is more than the largest allowed ({hi})")
    return n


def check_number(v, where: str) -> float:
    """``v`` as a finite float: an int, a float or a text holding a decimal number (module
    docstring), never a bool."""
    x = number_from_text(v)
    f = finite_float(x) if isinstance(x, (int, float)) else None   # 10**400: None, exit 2 (QA3)
    if f is None:
        shown = repr(v) if len(repr(v)) <= 60 else repr(v)[:57] + "..."
        raise LimitError(f"{where} must be a finite number, got {shown}")
    return f


def check_seed(v, where: str) -> int | None:
    """A random seed: None or a non-negative whole number."""
    return None if v is None else check_int(v, where, 0)


def check_object(v, where: str, optional: bool = True) -> dict:
    """``v`` as a dict; None (and a missing key) is ``{}`` when ``optional``."""
    if v is None and optional:
        return {}
    if not isinstance(v, dict):
        raise LimitError(f"{where} must be an object {{...}}, got {type(v).__name__}")
    return v


def check_list(v, where: str) -> list:
    if not isinstance(v, list):
        raise LimitError(f"{where} must be a list [...], got {type(v).__name__}")
    return v


def check_text(v, where: str) -> str:
    if not isinstance(v, str):
        raise LimitError(f"{where} must be a text, got {v!r}")
    return v


__all__ = ["MAX_RUNS", "MAX_CENTER_POINTS", "MAX_REPLICATES", "MAX_CANDIDATES", "MAX_EXCHANGE_CELLS",
           "MAX_STARTS", "MAX_ITER", "MAX_MC_N", "MAX_OFFERED_RUNS", "LimitError", "check_int", "check_number",
           "finite_float",
           "check_seed", "check_object", "check_list", "check_text", "number_from_text"]
