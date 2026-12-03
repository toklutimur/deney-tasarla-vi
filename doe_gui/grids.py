"""Editable factor and response grids (spreadsheet style), shared by the design wizard (on its
copy of the project) and the Faktörler / Yanıtlar windows (on the open project).

A grid shows one row per item plus an "Ekle..." row: typing a name there adds an item. Below
it: Yeni... / Düzenle... / Sil and a count ("Faktörler: 3"). Errors are listed in red under
the grid (plain text: names come from the user or a file).

``ConstraintGrid`` lists the linear constraints on the experimental region
(``project.constraints``): one coefficient column per quantitative factor, İşaret (≤ / ≥),
Sınır and the inequality as text ("Sıcaklık + 2 × Süre ≤ 200", plain text).

Factors: Ad, Kısaltma, Birim, Tür (Nicel / Nitel), Ayarlar ("40 – 60" for a quantitative
factor, "A, B, C" for a qualitative one: two or more levels separated by commas). Responses: Ad, Kısaltma, Birim, Koşul
(Gerekli / Kritik), Amaç (Yok / Maksimize / Minimize / Hedef), Min, Hedef, Maks; the last
five are the optimisation goal (``project.goals``); Formül makes the response a derived one (its
worksheet column is computed, ``doe.formula``). A formula that does not parse, names something
that is not a quantitative factor or a response, or makes a cycle is refused with a Turkish
message before anything changes. Renames reach the names inside every formula
(``update_formulas``) and the per-response exclusions (``excluded_for``) of the worksheet rows.

The grid never mutates the project silently: every change calls ``before(label)`` (the main
window's ``record_undo``), applies the items, then ``after()`` (``mark_dirty``).
"""

from __future__ import annotations

import re

from PySide6.QtCore import QItemSelectionModel, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont
from PySide6.QtWidgets import QHBoxLayout, QHeaderView, QPushButton, QTableWidget, QVBoxLayout, QWidget

from doe_gui.pages.base import ColoredHeader, cell_combo, fmt, item, plain_label, set_reason
from doe_gui.texts import TIPS
from doe_gui.project import (MAX_CONSTRAINTS, MAX_LEVELS, constraint_text, factor_levels, formula_message,
                             match_level, parse_number, rename_in, reserved_name, same_name)

KINDS = {"continuous": "Nicel", "categorical": "Nitel"}
CONDITIONS = {"normal": "Gerekli", "critical": "Kritik"}
GOALS = {"none": "Yok", "maximize": "Maksimize", "minimize": "Minimize", "target": "Hedef"}
ADD_TEXT = "Ekle..."
DASH = "–"

FACTOR_TIPS = {
    0: "<p><b>Ad</b>: faktörün adı (ör. Sıcaklık). Grafiklerde ve raporda bu ad görünür.</p>",
    1: "<p><b>Kısaltma</b>: kısa ad (ör. Temp). Boş bırakılırsa adın ilk harfleri kullanılır.</p>",
    2: "<p><b>Birim</b>: ör. °C, dk, g. İsteğe bağlı ama raporu okunur kılar.</p>",
    3: "<p><b>Tür</b>: <b>Nicel</b> faktör sayısal bir aralıkta ayarlanır (sıcaklık, süre). "
       "<b>Nitel</b> faktörün iki veya daha fazla adlandırılmış seviyesi vardır "
       "(tedarikçi A / B / C).</p>",
    4: "<p><b>Ayarlar</b>: nicel faktörde alt ve üst değer, ör. <b>40 – 60</b> veya <b>2,5 - 4</b>; "
       "nitel faktörde seviyeler virgülle ayrılarak, ör. <b>A, B</b> veya <b>Su, Etanol, Aseton</b>.</p>",
}
RESPONSE_TIPS = {
    0: "<p><b>Ad</b>: ölçtüğünüz sonucun adı (ör. Verim).</p>",
    1: "<p><b>Kısaltma</b>: kısa ad (ör. Ni%).</p>",
    2: "<p><b>Birim</b>: ör. %, mg/L. İsteğe bağlı.</p>",
    3: "<p><b>Koşul</b>: <b>Kritik</b> yanıt sınırların dışına çıkarsa optimum kabul edilmez.</p>",
    4: "<p><b>Amaç</b>: optimizasyonda yanıtla ne yapılacağı (maksimize, minimize, hedef değer).</p>",
    5: "<p><b>Min</b>: kabul edilebilir en düşük değer.</p>",
    6: "<p><b>Hedef</b>: ulaşmak istediğiniz değer.</p>",
    7: "<p><b>Maks</b>: kabul edilebilir en yüksek değer.</p>",
    8: TIPS["formula"],
}


def _is_number(v) -> bool:
    try:
        return parse_number(v) is not None
    except ValueError:
        return False


def settings_text(f: dict) -> str:
    if f.get("kind", "continuous") == "categorical":
        return ", ".join(factor_levels(f))
    lo, hi = f.get("low"), f.get("high")
    a = fmt(lo) if not isinstance(lo, str) else lo
    b = fmt(hi) if not isinstance(hi, str) else hi
    return f"{a} {DASH} {b}" if (a or b) else ""


def parse_settings(text: str, kind: str) -> tuple:
    """'40 – 60', '2,5 - 4', '-1 .. 1', '10 to 20' -> (low, high) numbers; 'A, B, C' -> a list
    of levels (2 to ``MAX_LEVELS``, distinct; separators , ; /). Raises ValueError with a
    Turkish message."""
    s = text.strip()
    if kind == "categorical":
        parts = [x.strip() for x in re.split(r"[;,/]", s) if x.strip()]
        if len(parts) < 2:
            raise ValueError("Nitel faktörün en az iki seviyesini virgülle ayırarak yazın "
                             f"(ör. A, B, C); girilen: '{text}'.")
        if len(parts) > MAX_LEVELS:
            raise ValueError(f"Nitel faktör en çok {MAX_LEVELS} seviye alabilir; girilen: {len(parts)}.")
        if len(set(parts)) != len(parts):
            raise ValueError(f"Nitel faktörün seviyeleri birbirinden farklı olmalı; girilen: '{text}'.")
        return parts
    m = re.fullmatch(r"\s*(\S+?)\s*(?:–|—|\.\.|;|\bto\b|\s-\s|(?<=\d)-(?=[\d−-]))\s*(\S+)\s*", s)
    if not m:
        raise ValueError(f"Ayarları '40 – 60' biçiminde yazın (alt – üst); girilen: '{text}'.")
    try:
        lo, hi = parse_number(m.group(1)), parse_number(m.group(2))
    except ValueError:
        raise ValueError(f"Ayarlar sayı olmalı (ör. 2,5 – 4); girilen: '{text}'.") from None
    if lo is None or hi is None:
        raise ValueError(f"Alt ve üst değeri yazın (ör. 40 – 60); girilen: '{text}'.")
    return lo, hi


def default_abbr(name: str) -> str:
    return re.sub(r"\s+", "", name)[:6]


def name_problem(old_items: list[dict], new_items: list[dict], other_names, kind: str) -> str | None:
    """Why the edited names cannot be taken (Turkish), or None. A renamed or new item may not
    take a reserved column name, the name of another item of the same table, or a name of the
    other table (factor and response names share the worksheet's columns): the edit is
    refused instead of letting two columns carry one name for a moment (QA3 D1/D2)."""
    other = set(other_names)
    other_kind = "yanıt" if kind == "faktör" else "faktör"
    # names the table has already: never "new", whatever row they move to after a row is
    # deleted or inserted (QA4 review: deleting the row above a loaded 'Tür' was refused)
    old_names = [(m.get("name") or "").strip() for m in old_items]
    more_empty = sum(1 for m in new_items if not (m.get("name") or "").strip()) > old_names.count("")
    for i, d in enumerate(new_items):
        name = (d.get("name") or "").strip()
        before = old_names[i] if i < len(old_names) else None
        if not name:
            if before and more_empty:   # an emptied name would orphan its column and data (QA4 D1)
                return (f"{kind.capitalize()} adı boş bırakılamaz; eski ad ('{before}') geri yazıldı. "
                        f"Silmek için satırı seçip 'Sil' düğmesini kullanın.")
            continue
        if name == before:
            continue
        if reserved_name(name) and name not in old_names:
            return f"'{name}' ayrılmış bir sütun adı; başka bir ad seçin."
        if name in other:
            return (f"'{name}' adı bir {other_kind} için kullanılıyor. Faktör ve yanıt adları birbirinden farklı "
                    "olmalı; başka bir ad seçin.")
        if any(j != i and (m.get("name") or "").strip() == name for j, m in enumerate(new_items)):
            return f"'{name}' adı başka bir {kind} için kullanılıyor; başka bir ad seçin."
        if name in old_names:   # a loaded name: a case-only pair from an older file still opens
            continue
        twin = next((n for n in other if same_name(n, name)), None)
        twin_kind = other_kind
        if twin is None:
            twin_kind = kind
            twin = next(((m.get("name") or "").strip() for j, m in enumerate(new_items)
                         if j != i and same_name((m.get("name") or "").strip(), name)), None)
        if twin is not None:
            return (f"'{name}' adı, '{twin}' {twin_kind} adından yalnızca büyük/küçük harf veya Türkçe harflerle "
                    "ayrılıyor; bu ikisi aynı ad sayılır. Başka bir ad seçin.")
    return None


_rename_in = rename_in   # one implementation, shared with the load-time strip (project.strip_names)


def _rename_keys(rows: list[dict], renames: dict) -> None:
    for row in rows:
        _rename_in(row, renames)


def rename_term(text: str, renames: dict) -> str:
    """A model term string with renamed factors ('Time*Catalyst' -> 'Süre*Catalyst', 'Time^2' ->
    'Süre^2'); all renames at once, so swapping two names works."""
    out = []
    for token in str(text).split("*"):
        base, sep, power = token.partition("^")
        name = base.strip()
        out.append(renames.get(name, name) + (sep + power.strip() if sep else ""))
    return "*".join(out)


def _term_factors(text: str) -> set[str]:
    return {t.partition("^")[0].strip() for t in str(text).split("*")}


def _powered(text: str, names: set) -> set[str]:
    """Factors of ``names`` that a term raises to a power >= 2 ('X^2', 'X*X', 'X^2*Y')."""
    seen: dict[str, int] = {}
    for token in str(text).split("*"):
        base, sep, power = token.partition("^")
        base = base.strip()
        try:
            n = int(power.strip()) if sep else 1
        except ValueError:
            n = 2   # an unreadable power is not a plain main effect either
        seen[base] = seen.get(base, 0) + n
    return {b for b, n in seen.items() if n >= 2 and b in names}


CONSTANT_TERMS = ("1", "-1", "const", "constant")


def update_models(p, renames: dict, removed: set) -> list[str]:
    """Per-response term lists (``fit["models"]``, 'Modeli düzenle') follow the factor table:
    a renamed factor is renamed in every term, a term with a removed factor is dropped, and so
    is a square (or higher power) of a qualitative factor, which no model can estimate (QA3 D5;
    the rest of the hand-made model stays; a list left with no term at all falls back to the
    'Model:' setting). Returns a Turkish note per response that lost a power term."""
    models = p.fit.get("models") or {}
    qualitative = {f.get("name") for f in p.factors if f.get("kind", "continuous") == "categorical"}
    notes = []
    for resp, terms in list(models.items()):
        kept, dropped = [], []
        for t in terms:
            if str(t).strip() in CONSTANT_TERMS:
                kept.append(t)
                continue
            if _term_factors(t) & removed:
                continue
            new = rename_term(t, renames)
            if _powered(new, qualitative):
                dropped.append(new)
                continue
            kept.append(new)
        models[resp] = kept
        if dropped:
            notes.append(f"'{resp}' modelinden nitel faktörün kare (üs) terimleri çıkarıldı: {', '.join(dropped)}. "
                         "Nitel bir faktörün karesi tahmin edilemez.")
    return notes


def update_formulas(p, renames: dict) -> None:
    """Names inside the derived responses' formulas follow a rename of a factor or a response
    (all renames at once, so a swap works). A removed name stays in the formula: the formula
    then reports it (``Project.formula_problems``) and its column stays empty until it is fixed."""
    if not renames or not any((r.get("formula") or "").strip() for r in p.responses):
        return
    from doe.formula import rename_formula   # lazy: doe imports numpy

    for r in p.responses:
        if (r.get("formula") or "").strip():
            r["formula"] = rename_formula(r["formula"], renames)


def rebound_notes(p, known_before: set, renames: dict) -> list[str]:
    """Turkish notes for formulas that name something which did not exist before this edit and
    exists now (a deleted response or factor whose name a new or renamed item took): the formula
    now uses the new item, silently otherwise. A rename's own new name is not reported (the
    formulas were renamed with it)."""
    formulas = p.derived_formulas()
    if not formulas:
        return []
    from doe.formula import FormulaError, references

    known_after = set(p.factor_names) | set(p.response_names)
    targets = set(renames.values())
    notes = []
    for name, text in formulas.items():
        try:
            refs = references(text)
        except FormulaError:
            continue
        taken = [r for r in refs if r not in known_before and r in known_after and r not in targets]
        if taken:
            notes.append(f"'{name}' formülü silinmiş bir adı kullanıyordu ({', '.join(taken)}); bu ad artık yeni "
                         "bir faktöre veya yanıta ait ve formül onun değerlerini kullanıyor. İstemediyseniz "
                         "formülü Yanıtlar penceresinde düzeltin.")
    return notes


def formula_problem(p, old_items: list[dict], new_items: list[dict]) -> str | None:
    """Why the formulas of the edited response items cannot be taken (Turkish), or None. Only a
    formula that is new or changed is checked (an existing one broken by a deleted factor is
    shown under the grid, it does not block other edits)."""
    old = {(o.get("name") or "").strip(): (o.get("formula") or "").strip() for o in old_items}
    changed = [d for i, d in enumerate(new_items) if (d.get("formula") or "").strip()
               and (d.get("formula") or "").strip() != (old_items[i].get("formula") or "").strip()
               if i < len(old_items)]
    if not changed:
        return None
    from doe.formula import derived_order

    formulas = {(d.get("name") or "").strip(): d["formula"].strip() for d in new_items
                if (d.get("formula") or "").strip()}
    known = set(p.factor_names) | {(d.get("name") or "").strip() for d in new_items}
    qualitative = {f.get("name") for f in p.factors if f.get("kind", "continuous") == "categorical"}
    problems = derived_order(formulas, known, qualitative)[1]
    for d in changed:
        name = (d.get("name") or "").strip()
        if name in problems:
            return (f"'{name}' formülü kullanılamaz: {formula_message(problems[name])}. Eski formül "
                    f"({old.get(name) or 'yok'}) geri yazıldı.")
    return None


def _level_map(levels: list[str]) -> dict[float, str]:
    """Number -> level text for the levels that read as numbers ('80' and '2,5')."""
    out = {}
    for lev in levels:
        try:
            v = parse_number(lev)
        except ValueError:
            continue
        if v is not None:
            out.setdefault(v, lev)
    return out


def _shown(v) -> str:
    return fmt(v) if not isinstance(v, str) else v


def _convert_kinds(p, old_factors: dict, renames: dict) -> list[str]:
    """Worksheet values follow a factor's kind (QA3 D4), in the same undo step as the edit:
    a qualitative factor's numbers become the level text they equal (80.0 -> '80' for the
    levels '40, 60, 80'), a quantitative factor's numeric texts become numbers ('80' -> 80.0).
    A value that matches no level / is no number is left as it is (the worksheet shows it and
    the fit reports it) and listed in the returned Turkish notes."""
    inverse = {new: old for old, new in renames.items()}
    notes = []
    for f in p.factors:
        name = f.get("name")
        old = old_factors.get(inverse.get(name, name))
        if not name or old is None:
            continue
        kind, old_kind = f.get("kind", "continuous"), old.get("kind", "continuous")
        if kind == "categorical":
            levels = [v.strip() for v in factor_levels(f)]
            changed = kind != old_kind or levels != [v.strip() for v in factor_levels(old)]
            unmatched = set()
            for row in p.worksheet:
                v = row.get(name)
                if isinstance(v, str) and v.strip() in levels:
                    continue
                if isinstance(v, str) or (isinstance(v, (int, float)) and not isinstance(v, bool)):
                    level = match_level(levels, v)   # the rule of typing and import (QA4 D6)
                    if level is not None:
                        row[name] = level
                    elif not isinstance(v, str) or v.strip():
                        unmatched.add(_shown(v).strip())
            if unmatched and changed:
                notes.append(f"'{name}': çalışma tablosundaki şu değerler hiçbir seviyeye uymuyor: "
                             f"{', '.join(sorted(unmatched)[:10])}. Bu hücreleri seviyelerden biriyle düzeltin.")
        elif old_kind == "categorical":
            bad = set()
            for row in p.worksheet:
                v = row.get(name)
                if isinstance(v, str):
                    try:
                        row[name] = parse_number(v)
                    except ValueError:
                        bad.add(v.strip())
            if bad:
                notes.append(f"'{name}': çalışma tablosundaki şu değerler sayı değil: {', '.join(sorted(bad)[:10])}. "
                             "Bu hücrelere sayı girin.")
    return notes


def level_edit(old_f: dict, new_f: dict) -> tuple[dict, list[str]]:
    """What an edit of a qualitative factor's level list means: ``(renames, removed)``, old
    level text -> new text and the old levels that are gone. Our choice:
    * a level text that is in both lists keeps its runs: texts in a comma list have no identity
      but their text, so a reorder ('A, B' -> 'B, A') moves no run and only changes the first
      level, the reference of the coding (the way to choose it);
    * an old level whose slot
      (index) holds a text that was not a level before is renamed to it ('A, B, C' -> 'A, X, C':
      B -> X). Every other old level is removed and every other new text is a new level, so
      '40, 60, 80' -> '40, 80, 100' removes 60 and adds 100 (it does not shift the 80 runs).
    A rename never lands on a level that has runs of its own: a list with a level twice
    ('A, C, C') is refused by ``parse_settings`` before it gets here, and a slot rename only
    takes a text that was not a level. Not both qualitative (a kind switch, ``_convert_kinds``)
    or a list with repeated levels (validation reports it): nothing."""
    none = ({}, [])
    if "categorical" not in {old_f.get("kind", "continuous")} & {new_f.get("kind", "continuous")}:
        return none
    old = [v.strip() for v in factor_levels(old_f)]
    new = [v.strip() for v in factor_levels(new_f)]
    if old == new or len(set(old)) != len(old) or len(set(new)) != len(new):
        return none
    kept, fresh = set(old) & set(new), set(new) - set(old)
    renames = {o: new[i] for i, o in enumerate(old) if o not in kept and i < len(new) and new[i] in fresh}
    return renames, [o for o in old if o not in kept and o not in renames]


def level_edits(p, items: list[dict], renames: dict) -> dict:
    """``{factor name (new): (old levels, level renames, removed levels)}`` for every
    qualitative factor whose level list the edit renames or shortens (``level_edit``)."""
    inverse = {new: old for old, new in renames.items()}
    old_factors = {f.get("name"): f for f in p.factors}
    out = {}
    for f in items:
        name = f.get("name")
        old = old_factors.get(inverse.get(name, name))
        if not name or old is None:
            continue
        lren, removed = level_edit(old, f)
        if lren or removed:
            out[name] = ([v.strip() for v in factor_levels(old)], lren, removed)
    return out


def _apply_level_edits(p, edits: dict) -> list[str]:
    """Worksheet cells and the optimiser's fixed level follow level renames (all at once, one
    pass per row); a removed level's fixed value is cleared. A cell holding a removed level
    keeps its text (our choice, not refused and not cleared: no run data is lost, the run can be
    excluded or set to another level, and ``_convert_kinds`` names the value in its note).
    Returns Turkish notes."""
    notes = []
    for name, (old_levels, lren, removed) in edits.items():
        n = 0
        for row in p.worksheet:
            lv = match_level(old_levels, row.get(name))
            if lv in lren:
                row[name] = lren[lv]
                n += 1
        lim = (p.optimizer.get("limits") or {}).get(name)
        if isinstance(lim, dict) and lim.get("fixed") is not None:
            lv = match_level(old_levels, lim["fixed"])
            if lv in lren:
                lim["fixed"] = lren[lv]
            elif lv in removed:
                del lim["fixed"]
        held = p.optimizer.get("held") or {}
        if held.get(name):   # the sweet spot's held level follows the same way (empty: the optimum)
            lv = match_level(old_levels, held[name])
            if lv in lren:
                held[name] = lren[lv]
            elif lv in removed:
                del held[name]
        if lren and n:   # nothing moved (no runs yet): no message box for a novice naming levels
            pairs = ", ".join(f"{o} → {v}" for o, v in lren.items())
            notes.append(f"'{name}' faktörünün seviyeleri yeniden adlandırıldı ({pairs}); çalışma tablosunda "
                         f"{n} hücre yeni adı aldı. Geri almak için Düzen → Geri al.")
    return notes


def switch_levels(p, name: str) -> list[str]:
    """Levels for a factor switched Nicel -> Nitel: the distinct numbers of its worksheet column
    when there are 2 to ``MAX_LEVELS`` of them (sorted, as the table shows them), else 'A, B'
    (our choice: the run data stays usable without retyping it)."""
    values = set()
    for row in p.worksheet:
        try:
            v = parse_number(row.get(name))
        except ValueError:
            return ["A", "B"]
        if v is not None:
            values.add(v)
    if 2 <= len(values) <= MAX_LEVELS:
        texts = [fmt(v, 10) for v in sorted(values)]
        if len(set(texts)) < len(texts):   # two numbers alike in 10 digits: full precision
            texts = [repr(v) for v in sorted(values)]
        return texts
    return ["A", "B"]


def switch_range(f: dict) -> tuple:
    """(low, high) for a factor switched Nitel -> Nicel: the smallest and largest numeric level
    when at least two levels are numbers, else -1 and 1."""
    numbers = sorted(_level_map([v.strip() for v in factor_levels(f)]))
    return (numbers[0], numbers[-1]) if len(numbers) >= 2 else (-1, 1)


def apply_factor_items(p, items: list[dict], renames: dict) -> list[str]:
    """Put edited factor items into the project; renamed factors keep their worksheet column,
    optimiser limits, Monte Carlo distribution, constraint coefficients and their terms in the
    per-response models (``update_models``); worksheet values follow a kind switch
    (``_convert_kinds``) and a level rename (``level_edit``), and so does the optimiser's fixed
    level. A name that another factor, a response or a reserved column already has raises
    ValueError (Turkish) before anything changes. Returns Turkish notes for the user (renamed
    levels, values that fit no level, dropped model terms)."""
    problem = name_problem(p.factors, items, p.response_names, "faktör")
    if problem:
        raise ValueError(problem)
    edits = level_edits(p, items, renames)
    known_before = set(p.factor_names) | set(p.response_names)
    old_factors = {f.get("name"): dict(f) for f in p.factors}
    old_names = set(p.factor_names)
    p.factors = items
    removed = old_names - set(renames) - set(p.factor_names)
    notes = update_models(p, renames, removed)
    _rename_keys(p.worksheet, renames)
    update_formulas(p, renames)
    if renames:
        _rename_in(p.optimizer.setdefault("limits", {}), renames)
        _rename_in(p.optimizer["monte_carlo"].setdefault("distributions", {}), renames)
        _rename_in(p.optimizer.setdefault("held", {}), renames)
        for c in p.constraints:
            _rename_in(c.setdefault("coefficients", {}), renames)
    level_notes = _apply_level_edits(p, edits)   # before _convert_kinds: renamed values match
    notes = level_notes + _convert_kinds(p, old_factors, renames) + notes
    # a constraint only takes quantitative factors: a removed factor, or one switched to
    # qualitative, leaves its coefficient column, so its coefficient goes too
    quantitative = {f["name"] for f in p.factors if f.get("kind", "continuous") != "categorical"}
    for c in p.constraints:
        c["coefficients"] = {n: a for n, a in (c.get("coefficients") or {}).items() if n in quantitative}
    # a qualitative factor only takes the fixed Monte Carlo distribution (QA4 D9)
    dists = p.optimizer["monte_carlo"].get("distributions") or {}
    for n in [n for n in dists if n in p.factor_names and n not in quantitative]:
        del dists[n]
    held = p.optimizer.get("held") or {}
    for n in [n for n in held if n not in p.factor_names]:   # a removed factor's held value goes
        del held[n]
    for row in p.worksheet:
        for n in p.factor_names:
            row.setdefault(n, None)
    p.sync_worksheet_columns(removed)
    return notes + rebound_notes(p, known_before, renames)


def apply_response_items(p, items: list[dict], renames: dict, goals: dict | None = None) -> list[str]:
    """Put edited response items (and their goals) into the project; renamed responses keep
    their worksheet column, goal and per-response model (``fit["models"]``). A name that a
    factor, another response or a reserved column already has raises ValueError (Turkish)
    before anything changes."""
    problem = name_problem(p.responses, items, p.factor_names, "yanıt")
    if problem:
        raise ValueError(problem)
    removed = set(p.response_names) - set(renames) - {d.get("name") for d in items}
    known_before = set(p.factor_names) | set(p.response_names)
    p.responses = items
    for r in p.responses:   # stored form of a formula: every name bracketed (doe.formula.canonical)
        if (r.get("formula") or "").strip():
            from doe.formula import canonical

            r["formula"] = canonical(r["formula"])
            r["derived"] = True
        else:
            r.pop("formula", None)
    _rename_keys(p.worksheet, renames)
    update_formulas(p, renames)
    names = set(p.response_names)
    for row in p.worksheet:   # per-response exclusions follow the response (renamed, or dropped with it)
        if row.get("excluded_for"):
            kept = [n for n in (renames.get(x, x) for x in row["excluded_for"]) if n in names]
            if kept:
                row["excluded_for"] = kept
            else:
                del row["excluded_for"]
    if renames:
        _rename_in(p.goals, renames)
        if isinstance(p.fit.get("models"), dict):
            _rename_in(p.fit["models"], renames)   # the response keeps its hand-made model
    for name, g in (goals or {}).items():
        p.goals[name] = g
    names = set(p.response_names)
    for name in [n for n in p.goals if n not in names]:
        del p.goals[name]
    p.sync_worksheet_columns(removed)
    return rebound_notes(p, known_before, renames)


class ItemGrid(QWidget):
    columns: list[str] = []
    tips: dict = {}
    count_text = ""
    name_role = "factor_head"
    undo_label = "tablo düzenleme"
    new_prefix = "Öğe"

    def __init__(self, project_fn, before=None, after=None, message=None, parent=None):
        super().__init__(parent)
        self.project_fn = project_fn
        self.before = before or (lambda label: None)
        self.after = after or (lambda: None)
        self.message = message or (lambda title, text: None)
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.table = QTableWidget(0, len(self.columns))
        self.header = ColoredHeader(self.table)
        self.table.setHorizontalHeader(self.header)
        self.table.setHorizontalHeaderLabels(self.columns)
        for j, tip in self.tips.items():
            self.table.horizontalHeaderItem(j).setToolTip(tip)
        self.header.set_roles({0: self.name_role})
        self.header.setSectionResizeMode(QHeaderView.Interactive)
        self.header.setStretchLastSection(False)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.setSelectionBehavior(QTableWidget.SelectItems)
        self.table.itemChanged.connect(self._item_changed)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.new_btn = QPushButton("Yeni...")
        self.new_btn.clicked.connect(self.add_row)
        self.edit_btn = QPushButton("Düzenle...")
        self.edit_btn.clicked.connect(self.edit_current)
        self.remove_btn = QPushButton("Sil")
        self.remove_btn.clicked.connect(self.remove_selected)
        for b in (self.new_btn, self.edit_btn, self.remove_btn):
            b.setMinimumWidth(80)
            row.addWidget(b)
        row.addStretch(1)
        self.count = plain_label()
        self.count.setObjectName("countLabel")
        row.addWidget(self.count)
        lay.addLayout(row)
        self.errors = plain_label()
        self.errors.setObjectName("errorText")
        self.errors.setWordWrap(True)
        lay.addWidget(self.errors)

    @property
    def project(self):
        return self.project_fn()

    # subclasses: items(), apply(items, renames, extra), validate(), write_row(i, d), read_row(i, old), new_item(name)
    def refresh(self) -> None:
        self._loading = True
        items = self.items()
        n = len(items)
        self.table.setRowCount(n + 1)
        for i, d in enumerate(items):
            self.write_row(i, d)
        self._write_add_row(n)
        self.table.setVerticalHeaderLabels([str(i) for i in range(1, n + 1)] + ["+"])
        self.table.resizeColumnsToContents()
        for j in range(self.table.columnCount()):
            self.table.setColumnWidth(j, max(self.table.columnWidth(j), self.min_width(j)))
        self._loading = False
        self.count.setText(f"{self.count_text}: {n}")
        self.show_errors()
        self._update_buttons()

    def min_width(self, j: int) -> int:
        return 90

    def _write_add_row(self, n: int) -> None:
        it = item(ADD_TEXT, editable=True)
        font = QFont(it.font())
        font.setItalic(True)
        it.setFont(font)
        from doe_gui import theme

        it.setForeground(QBrush(QColor(theme.color("placeholder"))))
        it.setToolTip("Yeni bir satır eklemek için buraya adı yazın.")
        self.table.setItem(n, 0, it)
        for j in range(1, self.table.columnCount()):
            self.table.removeCellWidget(n, j)
            self.table.setItem(n, j, item(""))

    def name_item(self, text: str):
        """The name cell, bold on the factor/response colour."""
        from doe_gui import theme

        it = item(text, editable=True)
        font = QFont(it.font())
        font.setBold(True)
        it.setFont(font)
        it.setBackground(QBrush(QColor(theme.color(self.name_role))))
        it.setForeground(QBrush(QColor(theme.color(self.name_role + "_fg"))))
        return it

    def text(self, i: int, c: int) -> str:
        it = self.table.item(i, c)
        return it.text().strip() if it else ""

    def _update_buttons(self) -> None:
        n = len(self.items())
        rows = {i.row() for i in self.table.selectedIndexes() if i.row() < n}
        set_reason(self.remove_btn, None, None if rows else "Silmek için önce tabloda bir satır seçin.",
                   "Seçili satırları siler.")
        set_reason(self.edit_btn, None, None if rows else "Düzenlemek için önce tabloda bir hücre seçin.",
                   "Seçili hücreyi düzenler (çift tıklamakla aynı).")

    def _item_changed(self, it) -> None:
        if self._loading:
            return
        n = len(self.items())
        if it.row() >= n:
            name = it.text().strip()
            if it.column() == 0 and name and name != ADD_TEXT:
                QTimer.singleShot(0, lambda: self.add_row(name))  # not inside the table's own signal
            else:
                QTimer.singleShot(0, self.refresh)
            return
        self.commit()

    def commit(self) -> None:
        """Read every row back from the widgets and apply it to the project."""
        old_items = self.items()
        new_items, errors = [], []
        for i, old in enumerate(old_items):
            d, err = self.read_row(i, old)
            new_items.append(d)
            if err:
                errors.append(err)
        renames = {o["name"]: n["name"] for o, n in zip(old_items, new_items)
                   if o.get("name") and n["name"] and o["name"] != n["name"]}
        refused = self.edit_problem(old_items, new_items)
        if refused:
            # refused before anything changes: the cell shows the old name again (QA3 D1/D2)
            self.message(*refused)
            QTimer.singleShot(0, self.refresh)
            return
        self.before(self.undo_label)
        notes = self.apply(new_items, renames) or []
        self.after()
        if errors:
            self.message("Geçersiz değer", "\n".join(errors))
        if notes:
            self.message(self.notes_title, "\n".join(notes))
        QTimer.singleShot(0, self.refresh)  # never rebuild the table inside its own signal
        self.show_errors()

    notes_title = "Tablo güncellendi"
    kind_text = "öğe"

    def other_names(self) -> list[str]:
        return []

    def name_problem(self, old_items: list[dict], new_items: list[dict]) -> str | None:
        return name_problem(old_items, new_items, self.other_names(), self.kind_text)

    def edit_problem(self, old_items: list[dict], new_items: list[dict]) -> tuple[str, str] | None:
        """(message title, text) of a refused edit, or None."""
        problem = self.name_problem(old_items, new_items)
        return ("Ad kullanılamaz", problem) if problem else None

    def add_row(self, name: str | None = None) -> None:
        items = self.items()
        typed = bool(name)
        if not name:
            n = len(items) + 1
            used = set(self.project.factor_names + self.project.response_names)
            while f"{self.new_prefix}{n}" in used:
                n += 1
            name = f"{self.new_prefix}{n}"
        problem = self.name_problem(items, items + [self.new_item(name)])
        if problem:
            self.message("Ad kullanılamaz", problem)
            self.refresh()
            return
        self.before(self.undo_label)
        notes = self.apply(items + [self.new_item(name)], {}) or []
        self.after()
        self.refresh()
        if notes:
            self.message(self.notes_title, "\n".join(notes))
        if typed:
            # typed into the 'Ekle...' row: keep going there, nothing highlighted (every name
            # cell looks the same; the cursor moves on to the next empty row)
            self.table.clearSelection()
            self.table.setCurrentCell(len(items) + 1, 0, QItemSelectionModel.NoUpdate)
        else:
            self.table.setCurrentCell(len(items), 0)

    def edit_current(self) -> None:
        it = self.table.currentItem()
        if it is None or it.row() >= len(self.items()):
            return
        if it.flags() & Qt.ItemIsEditable:
            self.table.editItem(it)

    def remove_selected(self) -> None:
        n = len(self.items())
        rows = sorted({i.row() for i in self.table.selectedIndexes() if i.row() < n}, reverse=True)
        if not rows:
            return
        items = self.items()
        for r in rows:
            del items[r]
        self.before(self.undo_label)
        self.apply(items, {})
        self.after()
        self.refresh()

    def show_errors(self) -> None:
        errs = self.validate()
        self.errors.setText("\n".join("• " + e for e in errs))
        self.errors.setVisible(bool(errs))


class FactorGrid(ItemGrid):
    columns = ["Ad", "Kısaltma", "Birim", "Tür", "Ayarlar"]
    tips = FACTOR_TIPS
    count_text = "Faktörler"
    name_role = "factor_head"
    undo_label = "faktör düzenleme"
    new_prefix = "Faktör"

    def min_width(self, j: int) -> int:
        return (150, 90, 80, 110, 140)[j]

    def items(self):
        return [dict(f) for f in self.project.factors]

    notes_title = "Faktör değişikliği"
    kind_text = "faktör"

    def other_names(self):
        return self.project.response_names

    def apply(self, items, renames):
        return apply_factor_items(self.project, items, renames)

    def validate(self):
        return self.project.validate_factors()

    def new_item(self, name):
        return {"name": name, "abbr": default_abbr(name), "unit": "", "kind": "continuous", "low": -1, "high": 1}

    def write_row(self, i, d):
        self.table.setItem(i, 0, self.name_item(d.get("name", "")))
        self.table.setItem(i, 1, item(d.get("abbr", "") or "", editable=True))
        self.table.setItem(i, 2, item(d.get("unit", "") or "", editable=True))
        cell_combo(self.table, i, 3, KINDS, d.get("kind", "continuous"), lambda *_: self._kind_changed())
        self.table.setItem(i, 4, item(settings_text(d), editable=True))

    def _kind_changed(self) -> None:
        if not self._loading:
            self.commit()

    def read_row(self, i, old):
        combo = self.table.cellWidget(i, 3)
        kind = combo.currentData() if combo else old.get("kind", "continuous")
        d = {**old, "name": self.text(i, 0), "abbr": self.text(i, 1), "unit": self.text(i, 2), "kind": kind}
        if kind != old.get("kind", "continuous"):
            # switching the kind keeps the row usable: numbers become levels A/B, levels -1/1
            # (the worksheet values follow in apply_factor_items: the same undo step)
            if kind == "categorical":
                lo, hi = old.get("low"), old.get("high")
                d["levels"] = (switch_levels(self.project, old.get("name"))
                               if (_is_number(lo) or _is_number(hi)) else factor_levels(old))
                d.pop("low", None)
                d.pop("high", None)
            else:
                levels = d.pop("levels", None)
                if not (_is_number(old.get("low")) and _is_number(old.get("high"))):
                    d["low"], d["high"] = switch_range({"levels": levels} if levels else old)
            return d, None
        text = self.text(i, 4)
        if text == settings_text(old):
            return d, None
        try:
            if kind == "categorical":
                d["levels"] = parse_settings(text, kind)
            else:
                d["low"], d["high"] = parse_settings(text, kind)
        except ValueError as e:
            return d, f"{d['name'] or 'Faktör'}: {e}"
        return d, None


class ResponseGrid(ItemGrid):
    columns = ["Ad", "Kısaltma", "Birim", "Koşul", "Amaç", "Min", "Hedef", "Maks", "Formül"]
    tips = RESPONSE_TIPS
    count_text = "Yanıtlar"
    name_role = "response_head"
    undo_label = "yanıt düzenleme"
    new_prefix = "Yanıt"
    BOUNDS = ("low", "target", "high")

    def min_width(self, j: int) -> int:
        return (150, 90, 70, 100, 110, 70, 70, 70, 160)[j]

    def items(self):
        return [dict(r) for r in self.project.responses]

    kind_text = "yanıt"

    def other_names(self):
        return self.project.factor_names

    def apply(self, items, renames):
        try:
            return apply_response_items(self.project, items, renames, getattr(self, "_goals", None))
        finally:
            self._goals = None

    def validate(self):
        return self.project.validate_responses() + self.project.formula_errors()

    def edit_problem(self, old_items, new_items):
        refused = super().edit_problem(old_items, new_items)
        if refused:
            return refused
        problem = formula_problem(self.project, old_items, new_items)
        return ("Formül kullanılamaz", problem) if problem else None

    def new_item(self, name):
        return {"name": name, "abbr": default_abbr(name), "unit": ""}

    def write_row(self, i, d):
        g = self.project.goals.get(d.get("name"), {}) or {}
        self.table.setItem(i, 0, self.name_item(d.get("name", "")))
        self.table.setItem(i, 1, item(d.get("abbr", "") or "", editable=True))
        self.table.setItem(i, 2, item(d.get("unit", "") or "", editable=True))
        cell_combo(self.table, i, 3, CONDITIONS, "critical" if g.get("critical") else "normal",
                   lambda *_: self._combo_changed())
        cell_combo(self.table, i, 4, GOALS, g.get("goal", "none"), lambda *_: self._combo_changed())
        for j, key in enumerate(self.BOUNDS, 5):
            self.table.setItem(i, j, item(fmt(g.get(key)), editable=True, align_right=True))
        self.table.setItem(i, 8, item(d.get("formula", "") or "", editable=True))

    def _combo_changed(self) -> None:
        if not self._loading:
            self.commit()

    def commit(self) -> None:
        self._goals = {}
        super().commit()

    def read_row(self, i, old):
        d = {**old, "name": self.text(i, 0), "abbr": self.text(i, 1), "unit": self.text(i, 2)}
        formula = self.text(i, 8)
        if formula != (old.get("formula") or "").strip():
            if formula:
                d["formula"] = formula
            else:   # cleared: a measured response again, keeping its last values
                d.pop("formula", None)
                d["derived"] = False
        g = dict(self.project.goals.get(old.get("name"), {}) or {})
        g.setdefault("weight", 1)
        cond, goal = self.table.cellWidget(i, 3), self.table.cellWidget(i, 4)
        g["critical"] = bool(cond and cond.currentData() == "critical")
        g["goal"] = goal.currentData() if goal else g.get("goal", "none")
        err = None
        for j, key in enumerate(self.BOUNDS, 5):
            text = self.text(i, j)
            try:
                g[key] = parse_number(text)
            except ValueError:
                err = f"{d['name'] or 'Yanıt'}: '{text}' bir sayı değil."
        if self._goals is not None and d["name"]:
            self._goals[d["name"]] = {k: g.get(k) for k in ("goal", "low", "target", "high", "weight", "critical")}
        return d, err


CONSTRAINT_TYPES = {"<=": "≤", ">=": "≥"}


class ConstraintGrid(QWidget):
    """Linear constraints of ``project_fn()``: one row per constraint. Same contract as the item
    grids: every change calls ``before(label)``, changes ``project.constraints``, then
    ``after()``. Names reach the table only as header and item text (plain text)."""

    undo_label = "kısıt düzenleme"

    def __init__(self, project_fn, before=None, after=None, message=None, parent=None):
        super().__init__(parent)
        self.project_fn = project_fn
        self.before = before or (lambda label: None)
        self.after = after or (lambda: None)
        self.message = message or (lambda title, text: None)
        self._loading = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.hint = plain_label("Her satır bir kısıt: katsayı × faktör toplamı ≤ (veya ≥) sınır, gerçek birimlerle. "
                                "Boş katsayı sıfırdır.")
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        self.table = QTableWidget(0, 0)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.itemChanged.connect(self._item_changed)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.add_btn = QPushButton("Kısıt ekle")
        self.add_btn.clicked.connect(self.add_constraint)
        self.remove_btn = QPushButton("Kısıtı sil")
        self.remove_btn.clicked.connect(self.remove_selected)
        for b in (self.add_btn, self.remove_btn):
            b.setMinimumWidth(80)
            row.addWidget(b)
        row.addStretch(1)
        self.count = plain_label()
        self.count.setObjectName("countLabel")
        row.addWidget(self.count)
        lay.addLayout(row)
        self.errors = plain_label()
        self.errors.setObjectName("errorText")
        self.errors.setWordWrap(True)
        lay.addWidget(self.errors)

    @property
    def project(self):
        return self.project_fn()

    def names(self) -> list[str]:
        """The factors a constraint can take: the quantitative ones, in factor order."""
        return [f["name"] for f in self.project.factors
                if f.get("kind", "continuous") != "categorical" and f.get("name")]

    def refresh(self) -> None:
        self._loading = True
        names, cons = self.names(), self.project.constraints
        t = self.table
        t.clearContents()
        t.setColumnCount(len(names) + 3)
        t.setHorizontalHeaderLabels(names + ["İşaret", "Sınır", "Kısıt"])
        t.setRowCount(len(cons))
        t.setVerticalHeaderLabels([str(i) for i in range(1, len(cons) + 1)])
        for i, c in enumerate(cons):
            coefs = c.get("coefficients") or {}
            for j, n in enumerate(names):
                t.setItem(i, j, item(fmt(coefs[n]) if n in coefs else "", editable=True, align_right=True))
            cell_combo(t, i, len(names), CONSTRAINT_TYPES, c.get("type", "<="),
                       lambda _=0, row=i: self._type_changed(row))
            t.setItem(i, len(names) + 1, item(fmt(c.get("rhs", 0)), editable=True, align_right=True))
            t.setItem(i, len(names) + 2, item(constraint_text(c, names)))
        t.resizeColumnsToContents()
        for j in range(len(names) + 2):
            t.setColumnWidth(j, max(t.columnWidth(j), 70))
        self._loading = False
        self.count.setText(f"Kısıtlar: {len(cons)}")
        self.show_errors()
        self._update_buttons()

    def _update_buttons(self) -> None:
        n = len(self.project.constraints)
        rows = {i.row() for i in self.table.selectedIndexes() if i.row() < n}
        full = n >= MAX_CONSTRAINTS
        no_factor = not self.names()
        set_reason(self.add_btn, None,
                   f"En çok {MAX_CONSTRAINTS} kısıt girilebilir." if full else
                   ("Kısıt için önce en az bir nicel faktör tanımlayın." if no_factor else None),
                   "Yeni bir doğrusal kısıt satırı ekler.")
        set_reason(self.remove_btn, None, None if rows else "Silmek için önce tabloda bir kısıt seçin.",
                   "Seçili kısıtları siler.")

    def add_constraint(self) -> None:
        if len(self.project.constraints) >= MAX_CONSTRAINTS or not self.names():
            return
        self.before(self.undo_label)
        self.project.constraints.append({"coefficients": {}, "type": "<=", "rhs": 0.0})
        self.after()
        self.refresh()
        self.table.setCurrentCell(len(self.project.constraints) - 1, 0)

    def remove_selected(self) -> None:
        cons = self.project.constraints
        rows = sorted({i.row() for i in self.table.selectedIndexes() if i.row() < len(cons)}, reverse=True)
        if not rows:
            return
        self.before(self.undo_label)
        for r in rows:
            del cons[r]
        self.after()
        self.refresh()

    def _type_changed(self, row: int) -> None:
        cons = self.project.constraints
        combo = self.table.cellWidget(row, len(self.names()))
        if self._loading or row >= len(cons) or combo is None or combo.currentData() == cons[row].get("type"):
            return
        self.before(self.undo_label)
        cons[row]["type"] = combo.currentData()
        self.after()
        QTimer.singleShot(0, self.refresh)

    def _item_changed(self, it) -> None:
        if self._loading:
            return
        cons, names = self.project.constraints, self.names()
        r, c = it.row(), it.column()
        if r >= len(cons) or c == len(names) or c > len(names) + 1:
            return
        try:
            v = parse_number(it.text())
        except ValueError:
            self.message("Geçersiz değer", f"'{it.text()}' bir sayı değil.")
            QTimer.singleShot(0, self.refresh)
            return
        self.before(self.undo_label)
        if c < len(names):
            coefs = cons[r].setdefault("coefficients", {})
            if v in (None, 0.0):
                coefs.pop(names[c], None)
            else:
                coefs[names[c]] = v
        else:
            cons[r]["rhs"] = 0.0 if v is None else v
        self.after()
        QTimer.singleShot(0, self.refresh)  # never rebuild the table inside its own signal

    def show_errors(self) -> None:
        errs = self.project.validate_constraints()
        self.errors.setText("\n".join("• " + e for e in errs))
        self.errors.setVisible(bool(errs))
