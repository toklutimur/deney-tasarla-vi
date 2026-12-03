"""Arithmetic formulas of derived responses (a response computed from other columns).

A formula is numbers, variables, ``+ - * /``, unary minus and parentheses; nothing else (no
functions, no powers, no ``eval``). It is parsed by a small recursive-descent parser whose length
(``MAX_FORMULA`` characters) and nesting (``MAX_DEPTH``) are capped; the compiled function
evaluates every sub-expression once and chains of ``+ - * /`` iteratively, so a hostile formula
can neither hang nor exhaust the stack. A missing input, a division by zero or a non-finite
result gives a missing value (None), never an exception.

Variables are names (projects, the CLI's ``derived`` key): ``[Yield] / [Purity] * 100``. A name
in square brackets may hold any character; a ``]`` inside it is written ``]]``. A name that is a
single word (letters, digits, '_', not starting with a digit) may also be written bare:
``Yield/Purity``. The stored form (``canonical``) brackets every name, so a rename
(``rename_formula``) can replace names token by token without touching numbers or other names.

``evaluate`` computes every derived column of a table in dependency order (a derived response
may use another one); a formula with an unknown name, a qualitative factor, a syntax error or a
cycle gives an empty column and a ``FormulaError`` for that response (our choice: a broken
formula never leaves stale values behind). No numpy: this module is pure Python.
"""

from __future__ import annotations

import math
import re
from typing import Callable, Iterable

MAX_FORMULA = 1000   # characters of a formula (our choice; real derived responses are short)
MAX_DEPTH = 50       # nesting of parentheses and unary minus

_NUM = r"(\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|\.\d+)"
_TOKEN_NAMES = re.compile(r"\s*(?:" + _NUM + r"|\[((?:[^\]]|\]\])*)\]|([^\W\d]\w*)|(.))")

MESSAGES = {
    "empty": "the formula is empty",
    "too_long": f"the formula is longer than {MAX_FORMULA} characters",
    "too_deep": f"parentheses or minus signs are nested deeper than {MAX_DEPTH}",
    "syntax": "cannot read the formula at {!r}",
    "unknown": "{!r} is not a factor or a response",
    "qualitative": "{!r} is a qualitative factor (a formula takes numbers only)",
    "cycle": "the formula refers to itself through {!r}",
    "input": "it uses the derived response {!r}, whose formula has an error",
}


class FormulaError(ValueError):
    """A formula that cannot be used. ``code`` is one of ``MESSAGES``' keys and ``detail`` the
    offending text (a name, a few characters); ``str()`` is an English sentence (the GUI builds
    its own Turkish text from ``code`` and ``detail``)."""

    def __init__(self, code: str, detail: str = ""):
        self.code, self.detail = code, detail
        super().__init__(MESSAGES[code].format(detail))


def bracket(name: str) -> str:
    """``name`` as a formula variable: ``[name]`` with ``]`` doubled."""
    return "[" + str(name).replace("]", "]]") + "]"


def _tokens(text: str) -> list[tuple]:
    """(kind, value, start, end) per token; kind 'num', 'name' (str) or 'op'. Raises
    FormulaError for a character that is not part of the language."""
    if len(text) > MAX_FORMULA:
        raise FormulaError("too_long")
    out, pos = [], 0
    while pos < len(text):
        m = _TOKEN_NAMES.match(text, pos)
        if m is None or m.end() == pos:
            raise FormulaError("syntax", text[pos:pos + 10])
        if m.group(1) is not None:
            out.append(("num", float(m.group(1)), m.start(1), m.end(1)))
        elif m.group(2) is not None:
            out.append(("name", m.group(2).replace("]]", "]"), m.start(2) - 1, m.end(2) + 1))
        elif m.group(3) is not None:
            out.append(("name", m.group(3), m.start(3), m.end(3)))
        else:
            op = m.group(m.lastindex)
            if op in "+-*/()":
                out.append(("op", op, m.start(m.lastindex), m.end(m.lastindex)))
            elif op.strip():
                raise FormulaError("syntax", text[m.start(m.lastindex):m.start(m.lastindex) + 10])
        pos = m.end()
    return out


def _compile(toks: list[tuple], index: Callable[[tuple], int]):
    """The parser proper over ``toks``; ``index(token)`` gives a variable token's position in the
    value list (or -1: always missing)."""
    toks = toks + [("end", None, 0, 0)]
    i = 0
    depth = 0

    def peek():
        return toks[i][:2]

    def take():
        nonlocal i
        t = toks[i]
        i += 1
        return t

    def deeper():
        nonlocal depth
        depth += 1
        if depth > MAX_DEPTH:
            raise FormulaError("too_deep")

    def atom():
        nonlocal depth
        tok = take()
        kind, v = tok[:2]
        if kind == "num":
            return lambda xs, v=v: v
        if kind == "name":
            j = index(tok)
            return lambda xs, j=j: xs[j] if 0 <= j < len(xs) else None
        if (kind, v) == ("op", "("):
            deeper()
            f = expr()
            depth -= 1
            if take()[:2] != ("op", ")"):
                raise FormulaError("syntax", ")")
            return f
        if (kind, v) == ("op", "-"):
            deeper()
            f = atom()
            depth -= 1

            def neg(xs, f=f):
                x = f(xs)  # evaluated once
                return None if x is None else -x
            return neg
        raise FormulaError("syntax", "" if v is None else str(v))

    def binary(sub, ops):
        def parse():
            first = sub()
            rest = []
            while peek()[0] == "op" and peek()[1] in ops:
                op = take()[1]
                rest.append((op, sub()))
            if not rest:
                return first

            def chain(xs, first=first, rest=rest):
                a = first(xs)
                for op, g in rest:  # iterative: no recursion over the chain length
                    a = _apply(a, g(xs), op)
                return a
            return chain
        return parse

    term = binary(atom, "*/")
    expr = binary(term, "+-")
    if len(toks) == 1:
        raise FormulaError("empty")
    f = expr()
    if peek()[0] != "end":
        raise FormulaError("syntax", str(peek()[1]))
    return f


def _apply(a, b, op):
    if a is None or b is None:
        return None
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    return None if b == 0 else a / b


def compile_formula(text: str, names: list[str], qualitative: Iterable[str] = ()):
    """A function of a value list aligned with ``names``; a name not in ``names`` or in
    ``qualitative`` raises FormulaError ('unknown' / 'qualitative')."""
    text = str(text).strip()
    position = {n: j for j, n in enumerate(names)}
    qual = set(qualitative)

    def index(tok):
        if tok[1] in qual:
            raise FormulaError("qualitative", tok[1])
        if tok[1] not in position:
            raise FormulaError("unknown", tok[1])
        return position[tok[1]]
    return _compile(_tokens(text), index)


def references(text: str) -> list[str]:
    """Names a formula (name syntax) uses, in order of first use. Raises FormulaError for a
    character outside the language or an over-long text."""
    return list(dict.fromkeys(t[1] for t in _tokens(str(text).strip()) if t[0] == "name"))


def rename_formula(text: str, renames: dict) -> str:
    """``text`` with every name replaced by ``renames.get(name, name)``, bracketed; numbers,
    operators and spacing unchanged. All renames at once, so swapping two names works. A text
    that does not tokenize is returned unchanged (it is reported where it is used)."""
    text = str(text).strip()
    try:
        toks = _tokens(text)
    except FormulaError:
        return text
    out, pos = [], 0
    for kind, v, start, end in toks:
        if kind == "name":
            out.append(text[pos:start] + bracket(renames.get(v, v)))
            pos = end
    out.append(text[pos:])
    return "".join(out)


def canonical(text: str) -> str:
    """The stored form of a formula: every name bracketed (``Yield/Purity`` -> ``[Yield]/[Purity]``)."""
    return rename_formula(text, {})


def derived_order(formulas: dict[str, str], known: Iterable[str],
                  qualitative: Iterable[str] = ()) -> tuple[list[str], dict[str, FormulaError]]:
    """(evaluation order, problems) of the derived responses ``formulas`` (name -> text).
    ``known``: every name a formula may use (factors and responses, derived ones included).
    A formula with a syntax error, an unknown or qualitative name, or one that is part of a
    cycle (a self-reference included) is a problem; a formula that uses a derived response with a
    problem gets code 'input'. Problem responses are not in the order."""
    known, qual = set(known), set(qualitative)
    problems: dict[str, FormulaError] = {}
    deps: dict[str, list[str]] = {}
    for name, text in formulas.items():
        try:
            refs = references(text)
            compile_formula(text, [r for r in refs if r in known and r not in qual] +
                            [r for r in refs if r in qual], qual)   # unknown/qualitative/syntax
        except FormulaError as e:
            problems[name] = e
            continue
        deps[name] = [r for r in refs if r in formulas]
    order: list[str] = []
    state: dict[str, int] = {}   # 1 visiting, 2 done

    def visit(start: str) -> None:
        # iterative depth-first search: a long chain of derived responses cannot exhaust the stack
        stack = [(start, iter(deps.get(start, ())))]
        state[start] = 1
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                stack.pop()
                state[node] = 2
                if node not in problems:
                    if any(d in problems for d in deps.get(node, ())):
                        bad = next(d for d in deps[node] if d in problems)
                        problems[node] = FormulaError("input", bad)
                    else:
                        order.append(node)
                continue
            if nxt in problems and nxt not in deps:
                continue   # its own error; reported for ``node`` when it is popped
            if state.get(nxt) == 1:   # back to a response on the current path: a cycle
                on_path = [n for n, _ in stack]
                for n in on_path[on_path.index(nxt):]:
                    problems.setdefault(n, FormulaError("cycle", nxt))
                continue
            if state.get(nxt) is None:
                state[nxt] = 1
                stack.append((nxt, iter(deps.get(nxt, ()))))
    for name in formulas:
        if name in deps and state.get(name) is None:
            visit(name)
    return order, problems


def evaluate(formulas: dict[str, str], rows: list[dict], value: Callable[[dict, str], float | None],
             known: Iterable[str], qualitative: Iterable[str] = ()) -> dict[str, FormulaError]:
    """Compute every derived column of ``rows`` in place (``row[name]`` = a float or None) and
    return the problems (name -> FormulaError; those columns are set to None). ``value(row,
    name)`` reads an input cell as a finite float or None. A non-finite result is None."""
    order, problems = derived_order(formulas, known, qualitative)
    for name in problems:
        for row in rows:
            row[name] = None
    for name in order:
        refs = references(formulas[name])
        f = compile_formula(formulas[name], refs)
        for row in rows:
            xs = [value(row, n) for n in refs]
            try:
                v = f(xs)
            except ArithmeticError:
                v = None
            row[name] = v if v is None or math.isfinite(v) else None
    return problems
