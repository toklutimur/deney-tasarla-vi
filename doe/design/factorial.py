"""Full and fractional factorial designs.

Fractional factorials 2^(k-p) are built from a full factorial in the k-p base
factors plus p generated columns. Each generator is a *word* over the base
factors stored as a bitmask (word lengths by bit counting).
Generators are chosen by a branch-and-bound search for minimum aberration
(Fries & Hunter 1980): the lexicographically smallest word-length pattern
(A3, A4, ...). A stored table replaces a runtime search (our choice), and we
compute that table ourselves: ``ff_table.json`` is
generated offline by ``python -m doe.design.gen_ff_table`` with this same
search and a per-entry wall-clock limit (k <= 15, up to 128 runs). Entries
whose search hit the limit keep the best generators found and are flagged
``proven: false``, reported as ``minimum_aberration_verified = False``. Sizes not in the table fall back to the
search with a wall-clock limit. Lookups are cached with ``functools.lru_cache``.

Factor letters are A, B, ..., skipping I (I denotes the identity in the
defining relation; our choice, the convention of Box, Hunter & Hunter).
"""

from __future__ import annotations

import json
import time
from functools import lru_cache
from pathlib import Path

import numpy as np

from doe.design.base import Design, DesignError, full_grid

LETTERS = "ABCDEFGHJKLMNOPQRSTUVWXYZ"

TABLE_PATH = Path(__file__).with_name("ff_table.json")
# Wall-clock limit (seconds) for the runtime fallback search; past it the best
# design found so far is returned and flagged ``minimum_aberration_verified = False``.
SEARCH_TIME_LIMIT = 10.0


def full_factorial(levels: int | list[int], n_factors: int | None = None) -> Design:
    """Full factorial. ``levels`` is an int (same for all) or a per-factor list.

    Two-level factors are coded -1/+1; L-level factors use L equally spaced
    coded levels on [-1, 1]. Standard order: first factor varies fastest.
    """
    if isinstance(levels, int):
        if n_factors is None:
            raise DesignError("n_factors is required when levels is an int")
        levels = [levels] * n_factors
    if any(L < 2 for L in levels):
        raise DesignError("every factor needs at least 2 levels")
    coded = full_grid(list(levels))
    return Design(coded, ["factorial"] * coded.shape[0], {"design": "full_factorial", "levels": list(levels)})


def word_string(mask: int) -> str:
    return "".join(LETTERS[i] for i in range(mask.bit_length()) if mask >> i & 1)


def _group(words: list[int]) -> list[int]:
    group = [0]
    for w in words:
        group = group + [g ^ w for g in group]
    return group[1:]


def word_length_pattern(words: list[int], k: int) -> list[int]:
    """Counts of defining words of length 1..k (index 0 = length 1)."""
    wlp = [0] * k
    for w in _group(words):
        wlp[w.bit_count() - 1] += 1
    return wlp


@lru_cache(maxsize=None)
def _table() -> dict:
    """Shipped generator table ``"k-p" -> base words`` (built offline)."""
    if not TABLE_PATH.exists():
        return {}
    data = json.loads(TABLE_PATH.read_text(encoding="utf-8"))
    return {key: (tuple(e["words"]), bool(e.get("proven", True))) for key, e in data["entries"].items()}


@lru_cache(maxsize=None)
def min_aberration_generators(k: int, p: int) -> tuple[tuple[int, ...], bool, str]:
    """Generator words for 2^(k-p): ``(base_words, verified, source)``.

    Looks the design up in the shipped table first (no runtime search for
    tabled sizes). Sizes not in the table fall back to the search
    with a wall-clock limit; ``verified`` is False if the limit was hit.
    """
    if p < 0 or k - p < 1:
        raise DesignError("need 0 <= p < k")
    if p == 0:
        return (), True, "full"
    entry = _table().get(f"{k}-{p}")
    if entry is not None:
        return entry[0], entry[1], "table"
    words, verified = search_min_aberration(k, p, SEARCH_TIME_LIMIT)
    return words, verified, "search"


def search_min_aberration(k: int, p: int, time_limit: float | None = None) -> tuple[tuple[int, ...], bool]:
    """Branch-and-bound search for minimum-aberration generator words.

    Adding a generator only adds words, so a partial word-length pattern
    that is already lexicographically worse than the incumbent is pruned.
    With ``time_limit`` (seconds) the search stops once the limit has passed
    and an incumbent exists; it then returns ``verified = False``.
    """
    base = k - p
    if p < 0 or base < 1:
        raise DesignError("need 0 <= p < k")
    if p == 0:
        return (), True
    candidates = [m for m in range(1, 1 << base) if m.bit_count() >= 2]
    if len(candidates) < p:
        raise DesignError(f"2^({k}-{p}) is impossible: only {len(candidates)} interaction columns in {1 << base} runs")
    best: list = [None, None]  # wlp tuple, words
    deadline = None if time_limit is None else time.monotonic() + time_limit
    state = {"nodes": 0, "stopped": False}

    def full_mask(word: int, j: int) -> int:
        return word | (1 << (base + j))

    def dfs(start: int, chosen: list[int], group: list[int], wlp: list[int]) -> None:
        if state["stopped"]:
            return
        state["nodes"] += 1
        # Checked on every node: at large p one node builds a 2^p-word group,
        # so a sparser check lets the search overrun its limit by minutes.
        if deadline is not None and best[0] is not None and time.monotonic() > deadline:
            state["stopped"] = True
            return
        if len(chosen) == p:
            current = tuple(wlp)
            if best[0] is None or current < best[0]:
                best[0], best[1] = current, list(chosen)
            return
        j = len(chosen)
        for ci in range(start, len(candidates) - (p - j) + 1):
            # Symmetry cut: permuting base factors maps a set's first (heaviest,
            # lowest-mask) word onto the lowest mask of that weight, and the
            # word-length pattern does not depend on the labels. So level 0
            # only needs the first candidate of each weight.
            if j == 0 and ci > 0 and candidates[ci].bit_count() == candidates[ci - 1].bit_count():
                continue
            w = full_mask(candidates[ci], j)
            added = [w] + [g ^ w for g in group]
            new_wlp = list(wlp)
            for a in added:
                new_wlp[a.bit_count() - 1] += 1
            if best[0] is not None and tuple(new_wlp) > best[0]:
                continue
            chosen.append(candidates[ci])
            dfs(ci + 1, chosen, group + added, new_wlp)
            chosen.pop()
            if state["stopped"]:
                return

    # Visit high-weight words first: they give long defining words, so a good
    # incumbent is found early and pruning bites.
    candidates.sort(key=lambda m: (-m.bit_count(), m))
    # Greedy incumbent: add, one generator at a time, the word that keeps the
    # partial word-length pattern smallest. It is usually close to optimal,
    # so a time-limited search returns a good design, not the first leaf.
    chosen, group, wlp = [], [], [0] * k
    for j in range(p):
        pick = None
        for c in candidates:
            if c in chosen:
                continue
            w = full_mask(c, j)
            added = [w] + [g ^ w for g in group]
            trial = list(wlp)
            for a in added:
                trial[a.bit_count() - 1] += 1
            if pick is None or tuple(trial) < pick[0]:
                pick = (tuple(trial), c, added)
        wlp = list(pick[0])
        chosen.append(pick[1])
        group = group + pick[2]
    best[0], best[1] = tuple(wlp), chosen
    dfs(0, [], [], [0] * k)
    return tuple(best[1]), not state["stopped"]


def parse_generator(text: str, base: int, letters: str = LETTERS) -> tuple[int, int]:
    """Parse ``"E=ABC"`` (or ``"E=-ABC"``) into (base-word bitmask, sign)."""
    if "=" not in text:
        raise DesignError(f"generator {text!r} must look like 'E=ABC'")
    _, rhs = text.replace(" ", "").split("=", 1)
    sign = 1
    if rhs.startswith("-"):
        sign, rhs = -1, rhs[1:]
    mask = 0
    for ch in rhs:
        i = letters.find(ch)
        if i < 0 or i >= base:
            raise DesignError(f"generator {text!r}: {ch!r} is not a base factor")
        mask |= 1 << i
    if mask.bit_count() < 2:
        raise DesignError(f"generator {text!r} must use at least two base factors")
    return mask, sign


def fractional_factorial(k: int, p: int, generators: list[str] | None = None) -> Design:
    """2^(k-p) fractional factorial with resolution and defining relation."""
    if k > len(LETTERS):
        raise DesignError(f"at most {len(LETTERS)} factors are supported")
    base = k - p
    if generators:
        if len(generators) != p:
            raise DesignError(f"expected {p} generators, got {len(generators)}")
        parsed = [parse_generator(g, base) for g in generators]
        words = tuple(m for m, _ in parsed)
        signs = [s for _, s in parsed]
        verified, source = None, "user"
    else:
        words, verified, source = min_aberration_generators(k, p)
        signs = [1] * p
    core = full_grid([2] * base)
    cols = [core[:, i] for i in range(base)]
    for j, (w, s) in enumerate(zip(words, signs)):
        col = np.ones(core.shape[0]) * s
        for i in range(base):
            if w >> i & 1:
                col = col * core[:, i]
        cols.append(col)
    coded = np.column_stack(cols)
    full_words = [w | (1 << (base + j)) for j, w in enumerate(words)]
    group = _group(full_words)
    wlp = word_length_pattern(full_words, k)
    resolution = min((w.bit_count() for w in group), default=None)
    info = {
        "design": "fractional_factorial",
        "k": k,
        "p": p,
        "generators": [
            f"{LETTERS[base + j]}={'-' if signs[j] < 0 else ''}{word_string(w)}" for j, w in enumerate(words)
        ],
        "defining_relation": ["I"] + sorted((word_string(w) for w in group), key=lambda s: (len(s), s)),
        "resolution": resolution,
        "word_length_pattern": {str(L + 1): c for L, c in enumerate(wlp) if c},
        "minimum_aberration_verified": verified,
        "generator_source": source,
    }
    return Design(coded, ["factorial"] * coded.shape[0], info)


def roman(n: int | None) -> str:
    if n is None:
        return "full"
    vals = [(10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, s in vals:
        while n >= v:
            out, n = out + s, n - v
    return out


def foldover(design: Design) -> Design:
    """Append the mirror image (all signs switched)."""
    d = Design(np.vstack([design.coded, -design.coded]), design.run_type * 2, dict(design.info))
    d.info["foldover"] = True
    return d


__all__ = [
    "full_factorial",
    "fractional_factorial",
    "min_aberration_generators",
    "word_length_pattern",
    "foldover",
    "roman",
]
