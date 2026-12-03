"""Model terms on coded factors.

A term is a sorted tuple of factor indices with repetition: ``()`` is the
constant, ``(0,)`` is A, ``(0, 1)`` is A*B, ``(0, 0)`` is A^2. Models:

* ``linear``      constant + main effects
* ``interaction`` linear + all two-factor interactions
* ``quadratic``   interaction + all squares
* a list of term strings, e.g. ``["A", "B", "A*B", "A^2"]`` (constant added
  automatically unless ``"-1"`` is given).

Hierarchy (used by model refinement): a term is *required* while any other
term in the model contains it as a sub-multiset (A is required by A*B and A^2).

Limits on custom term lists (our choice; term lists can come from untrusted
project files, and an unbounded degree makes parsing and hierarchy
checks blow up): a term has degree at most ``MAX_DEGREE`` = 3 (cubic: A^3,
A^2*B, A*B*C, the highest order process models use in practice; ``model_matrix`` handles any
degree, the cap only bounds the input), a term string is at most
``MAX_TERM_TEXT`` characters, and a list has at most ``MAX_TERMS`` entries
(the full cubic of 20 factors has 1771 terms; of 12 factors, 455).

Qualitative factors with k > 2 levels (``categorical`` given as ``{index: levels}``
or ``{index: k}``, e.g. ``FactorSet.qual``): a term stays one entry over factors
(A, A*B), but ``model_matrix`` gives it one column per combination of contrast
columns. A k-level factor has k - 1 sum-to-zero ("regular", effect) contrast
columns: for non-reference level c (c = 1..k-1) the column is +1 at level c,
-1 at the reference level (the first one) and 0 elsewhere, so every column sums
to zero over the levels (effect coding, e.g. Montgomery); this is our choice, with the *first* level as reference so that k = 2 reduces to the
-1/+1 column of a 2-level factor (identical numbers to the 2-level case). The
effect of the reference level is minus the sum of the others. A model term
with a qualitative factor of k levels therefore has (k - 1) times the columns of
the same term without it: k - 1 degrees of freedom for a main effect. A
qualitative factor never appears squared. Column labels name the level:
``Solvent[EtOH]``, ``Solvent[EtOH]*Temp``.
"""

from __future__ import annotations

from collections import Counter
from functools import lru_cache
from itertools import combinations, product
from typing import Sequence

import numpy as np

Term = tuple


MAX_DEGREE = 3         # highest term degree (our choice: cubic, see the module docstring)
MAX_TERM_TEXT = 1000   # characters of one term string (our choice: three 100-character names fit)
MAX_TERMS = 2000       # entries of one custom term list (our choice: above the full cubic of 20 factors)


class TermError(ValueError):
    """Invalid model specification."""


def check_term_text(text: str) -> int:
    """Degree of a term string, checked without factor names: at most ``MAX_TERM_TEXT``
    characters and degree at most ``MAX_DEGREE`` (the constant has degree 0). Raises
    ``TermError`` before anything proportional to the degree is built."""
    text = str(text).strip()
    if len(text) > MAX_TERM_TEXT:
        raise TermError(f"term of {len(text)} characters is longer than {MAX_TERM_TEXT}")
    if text in ("1", "const", "constant", "-1"):
        return 0
    degree = 0
    for token in text.split("*"):
        power = 1
        if "^" in token:
            try:
                power = int(token.split("^", 1)[1])
            except ValueError:
                raise TermError(f"invalid power in term {text[:60]!r}") from None
        if power < 1:
            raise TermError(f"invalid power in term {text[:60]!r}")
        degree += power
        if degree > MAX_DEGREE:
            raise TermError(f"term {text[:60]!r} has degree above {MAX_DEGREE} (at most cubic terms)")
    return degree


def term_name(term: Term, names: Sequence[str]) -> str:
    if not term:
        return "1"
    parts = []
    for idx, power in sorted(Counter(term).items()):
        parts.append(names[idx] if power == 1 else f"{names[idx]}^{power}")
    return "*".join(parts)


def parse_term(text: str, names: Sequence[str]) -> Term:
    text = text.strip()
    check_term_text(text)
    if text in ("1", "const", "constant"):
        return ()
    idx: list[int] = []
    for token in text.split("*"):
        token = token.strip()
        power = 1
        if "^" in token:
            base, p = token.split("^", 1)
            token, power = base.strip(), int(p)
        if token not in names:
            raise TermError(f"unknown factor {token!r} in term {text!r}")
        if power < 1:
            raise TermError(f"invalid power in term {text!r}")
        idx.extend([list(names).index(token)] * power)
    return tuple(sorted(idx))


def parse_terms(items: Sequence[str], names: Sequence[str], categorical: Sequence[int] = ()) -> list[Term]:
    """Parse term strings. The constant, when present, is always put first. At most
    ``MAX_TERMS`` strings, each within ``check_term_text``'s limits."""
    if len(items) > MAX_TERMS:
        raise TermError(f"{len(items)} terms is more than {MAX_TERMS}")
    no_const = any(str(t).strip() == "-1" for t in items)
    terms = [parse_term(t, names) for t in items if str(t).strip() != "-1"]
    if no_const and () in terms:
        raise TermError("'-1' (no constant) conflicts with an explicit constant term")
    out: list[Term] = [] if no_const else [()]
    for t in terms:
        if t not in out:
            out.append(t)
    for t in out:
        if any(t.count(i) > 1 for i in categorical):
            raise TermError(f"term {term_name(t, names)}: a categorical (qualitative) factor cannot be squared")
    return out


def expand_model(model, n_factors: int, names: Sequence[str] | None = None,
                 categorical: Sequence[int] = ()) -> list[Term]:
    """Expand a model name or custom term list into a term list.

    Squares of categorical factors are left out of ``quadratic`` (a level
    indicator squared carries no new information).
    """
    if isinstance(model, str):
        k = n_factors
        terms: list[Term] = [()] + [(i,) for i in range(k)]
        if model == "linear":
            return terms
        terms += [pair for pair in combinations(range(k), 2)]
        if model == "interaction":
            return terms
        if model == "quadratic":
            return terms + [(i, i) for i in range(k) if i not in set(categorical)]
        raise TermError(f"unknown model {model!r}; use linear/interaction/quadratic or a term list")
    if not isinstance(model, (list, tuple)) or not all(isinstance(t, str) for t in model):
        raise TermError(f"model must be linear, interaction, quadratic or a list of term texts, got {model!r}"[:200])
    if names is None:
        raise TermError("factor names are needed to parse a custom term list")
    return parse_terms(list(model), names, categorical)


def qual_levels(categorical) -> dict[int, int]:
    """``{factor index: number of levels}`` for categorical factors with more than 2 levels.
    ``categorical`` is a sequence of indices (all 2-level), ``{index: k}`` or
    ``{index: levels}``."""
    if not isinstance(categorical, dict):
        return {}
    out = {}
    for j, v in categorical.items():
        k = int(v) if isinstance(v, (int, np.integer)) else len(v)
        if k > 2:
            out[int(j)] = k
    return out


def _level_index(x: np.ndarray, k: int) -> np.ndarray:
    """Level index (0..k-1) of position codes ``-1 + 2 i / (k - 1)``; anything else raises."""
    with np.errstate(invalid="ignore"):
        idx = np.rint((x + 1.0) * (k - 1) / 2.0)
    ok = np.isfinite(idx) & (idx >= 0) & (idx <= k - 1)
    codes = np.linspace(-1.0, 1.0, k)
    if ok.all():
        ok &= np.isclose(x, codes[idx.astype(int)])
    if not ok.all():
        raise TermError(f"a {k}-level categorical factor column holds a value that is not a level code")
    return idx.astype(int)


def contrast(x: np.ndarray, k: int) -> np.ndarray:
    """Sum-to-zero contrast columns (n x (k-1)) of a k-level factor's position codes."""
    idx = _level_index(np.asarray(x, dtype=float), k)
    out = np.zeros((idx.size, k - 1))
    for c in range(1, k):
        out[idx == c, c - 1] = 1.0
    out[idx == 0, :] = -1.0
    return out


def _qual_parts(t: Term, ql: dict) -> list[int]:
    q = [i for i in sorted(set(t)) if i in ql]
    for i in q:
        if t.count(i) > 1:
            raise TermError("a categorical (qualitative) factor cannot be squared")
    return q


def term_width(t: Term, categorical=()) -> int:
    """Number of model-matrix columns of term ``t``."""
    ql = qual_levels(categorical)
    w = 1
    for i in _qual_parts(t, ql):
        w *= ql[i] - 1
    return w


def n_columns(terms: Sequence[Term], categorical=()) -> int:
    return int(sum(term_width(t, categorical) for t in terms))


def column_terms(terms: Sequence[Term], categorical=()) -> list[int]:
    """Index into ``terms`` of every model-matrix column."""
    return [i for i, t in enumerate(terms) for _ in range(term_width(t, categorical))]


def column_names(terms: Sequence[Term], names: Sequence[str], categorical=()) -> list[str]:
    """Label of every model-matrix column: the term name, with ``Factor[level]`` for each
    qualitative factor of more than 2 levels (levels from ``categorical`` when it maps an
    index to its levels, else ``L2``, ``L3``, ...)."""
    ql = qual_levels(categorical)
    lv = {j: [str(x) for x in v] if not isinstance(v, (int, np.integer)) else [f"L{c + 1}" for c in range(int(v))]
          for j, v in (categorical.items() if isinstance(categorical, dict) else ())}
    out = []
    for t in terms:
        q = _qual_parts(t, ql)
        if not q:
            out.append(term_name(t, names))
            continue
        for combo in product(*(range(1, ql[i]) for i in q)):
            pick = dict(zip(q, combo))
            parts = []
            for idx, power in sorted(Counter(t).items()):
                if idx in pick:
                    parts.append(f"{names[idx]}[{lv[idx][pick[idx]]}]")
                else:
                    parts.append(names[idx] if power == 1 else f"{names[idx]}^{power}")
            out.append("*".join(parts))
    return out


@lru_cache(maxsize=512)
def _matrix_plan(terms: tuple, ql_items: tuple, n_factors: int):
    """How ``model_matrix`` builds its columns, worked out once per model (the optimiser
    evaluates one model thousands of times). Every column is the product, left to right, of a
    sequence of source columns: the factor columns of the term in term order, then one contrast
    column per qualitative factor (sorted by index), the order of the plain loop
    ``col = 1; col = col * x_i; ...``. Shorter sequences are padded at the end with a column of
    ones. ``1 * z == z`` exactly in IEEE arithmetic (NaN, inf and -0 included), so the padded
    products are bit-identical to the loop. Returns ``(con_factors, sources)``: ``con_factors``
    lists ``(j, k)`` whose contrast columns follow the ``n_factors`` factor columns in the
    source matrix, then one column of ones; ``sources`` holds one index array per position."""
    ql = dict(ql_items)
    used = sorted(j for j in ql if any(j in t for t in terms))
    offset, pos = {}, n_factors
    for j in used:
        offset[j] = pos
        pos += ql[j] - 1
    one = pos
    seqs = []
    for t in terms:
        if any(not 0 <= int(i) < n_factors for i in t):
            raise TermError(f"term {t!r} refers to a factor index outside 0..{n_factors - 1}")
        q = _qual_parts(t, ql)
        base = [int(i) for i in t if i not in ql]
        if not q:
            seqs.append(base)
            continue
        for combo in product(*(range(ql[i] - 1) for i in q)):
            seqs.append(base + [offset[i] + cc for i, cc in zip(q, combo)])
    depth = max([len(s) for s in seqs] + [1])
    sources = tuple(np.array([s[m] if m < len(s) else one for s in seqs], dtype=np.intp) for m in range(depth))
    return tuple((j, ql[j]) for j in used), sources


def model_matrix(coded: np.ndarray, terms: Sequence[Term], categorical=()) -> np.ndarray:
    """Model matrix of coded settings. Without qualitative factors of more than 2 levels
    (``categorical`` empty or a plain index list) one column per term, the product of its
    factor columns; a k-level factor contributes its k - 1 contrast columns (module
    docstring), one column per combination. Built from a cached plan (``_matrix_plan``): the
    same products in the same order as a column-by-column loop, so the numbers are identical."""
    x = np.atleast_2d(np.asarray(coded, dtype=float))
    ql = qual_levels(categorical)
    try:   # terms are tuples already (fit, model files): hashing the tuple is the cheap key
        plan = _matrix_plan(tuple(terms), tuple(sorted(ql.items())), x.shape[1])
    except TypeError:   # a term given as a list
        plan = _matrix_plan(tuple(tuple(t) for t in terms), tuple(sorted(ql.items())), x.shape[1])
    con_factors, sources = plan
    n = x.shape[0]
    if n == 1 and not con_factors:   # one point (the optimiser): 1-D gathers are cheaper
        z = np.append(x[0], 1.0)
        out = z[sources[0]]
        for s in sources[1:]:
            out = out * z[s]
        return out.reshape(1, -1)
    z = np.concatenate([x] + [contrast(x[:, j], k) for j, k in con_factors] + [np.ones((n, 1))], axis=1)
    out = z[:, sources[0]]
    for s in sources[1:]:
        out = out * z[:, s]
    # C order, as a freshly stacked matrix (a matrix product may take another path otherwise)
    return np.ascontiguousarray(out)


def contains(big: Term, small: Term) -> bool:
    """True if ``small`` is a proper sub-multiset of ``big``."""
    if len(small) >= len(big):
        return False
    cb, cs = Counter(big), Counter(small)
    return all(cb[k] >= v for k, v in cs.items())


def removable_terms(terms: Sequence[Term]) -> list[Term]:
    """Terms that may be dropped without breaking hierarchy (never the constant)."""
    return [t for t in terms if t and not any(contains(o, t) for o in terms if o != t)]


def max_order(terms: Sequence[Term]) -> int:
    return max((len(t) for t in terms), default=0)


def has_squares(terms: Sequence[Term]) -> bool:
    return any(len(t) != len(set(t)) for t in terms)
