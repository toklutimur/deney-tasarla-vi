"""The ``.doeproj`` project: everything the user entered, as plain JSON.

A project holds the inputs only (factors, responses, design settings, the
worksheet, fit settings, goals and optimiser settings). Fitted models and
optimisation results are recomputed from these inputs, never stored, so a
saved project cannot carry results that disagree with its data (our choice).

Worksheet rows are dicts keyed by column name: ``run_order``, ``std_order``,
``run_type``, ``exp_name`` (text, "N1".."Nn" by default), ``include`` (true/false:
an excluded row stays in the table but is left out of the fit) plus one key per
factor and per response. A missing response value is ``None``. Factor values are
natural units (numbers, or the level text for a categorical factor).

Format history: version 1 (app versions 1.0-1.2) had no ``exp_name``/``include``
row keys, no ``abbr`` on factors and responses, no ``design.objective`` and no
``fit.models``; ``from_dict`` migrates such files on load (rows get "N<std_order>"
and ``include = true``). Version 2 (1.3-1.4) stored a categorical factor's two levels
in ``low``/``high``. Version 3 (from 1.5) stores ``levels``: a list of 2 or more level
texts (at most ``doe.factors.MAX_LEVELS``); ``from_dict`` moves ``low``/``high`` of an older
categorical factor into ``levels`` (``migrate_factor``). Version 4 (from 1.5) keeps the linear
constraints on the experimental region in a top-level ``constraints`` list (they restrict the
design and the optimiser alike); versions 1-3 kept them in ``design.constraints`` (used by the
D-optimal design only), and ``from_dict`` moves them up. A constraint is
``{"coefficients": {factor: number}, "type": "<=" | ">=", "rhs": number}`` in natural units
(``doe.constraints``); at most ``MAX_CONSTRAINTS``. Version 5 (from 1.6) adds two optional
fields: a response may carry ``formula`` (a derived response: its worksheet column is computed
from the other columns by ``doe.formula`` and kept up to date, ``recompute_derived``), and a
worksheet row may carry ``excluded_for``, a list of response names whose model leaves that run
out (a per-response exclusion; ``include`` still excludes the run from every model).
Older files have neither and need no change; the version was raised so that 1.5 refuses a file
whose exclusions it would silently ignore.

Version 6 (2.0) renamed the default desirability scheme to ``"distance"``; ``_from_checked``
migrates the ``optimizer.scheme`` of a format 1-5 file when it holds the old default name
(recognised by its sha256, ``OLD_DEFAULT_SCHEME_SHA256``); any other unknown value is still
rejected by ``_check_choices``.

An older file may carry ``design.imported`` (a label shown instead of the design type, written by
the import of 1.3-1.6, which is gone); it still loads, and the key is dropped when the wizard
builds a new design.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import re
from pathlib import Path

from doe_gui import APP_NAME, __version__

FORMAT = "doeproj"
FORMAT_VERSION = 6
MAX_CONSTRAINTS = 20   # equals doe.constraints.MAX_CONSTRAINTS (local copy: no numpy import here)
CONSTRAINT_TYPES = ("<=", ">=")
MAX_LEVELS = 50   # levels of a categorical factor; equals doe.factors.MAX_LEVELS (kept here so this
                  # module does not import numpy; tests/test_gui_qualitative.py checks they agree)
RUN_COLUMNS = ("run_order", "std_order", "run_type")
META_COLUMNS = ("exp_name", "include")
RESERVED = RUN_COLUMNS + META_COLUMNS
# row keys that are not worksheet columns: names no factor or response may take either
ROW_KEYS = ("excluded_for",)
# sha256 of the lower-cased name the default desirability scheme had in format 1-5 files (the
# name itself is not kept in the source); ``_from_checked`` maps exactly that value to "distance"
OLD_DEFAULT_SCHEME_SHA256 = "6fad3f3b5739723f83eba1104ecfc2dbec91bfe9295eef9a48607d9271f0ea3f"
MAX_FORMULA = 1000   # equals doe.formula.MAX_FORMULA (local copy: doe.formula is imported lazily)
# Turkish headers a user may type, and the worksheet shows (Deney No = standard order and
# Çalışma Sırası = run order). Import maps them to the run columns,
# so no factor or response may carry one of them either (QA4 D7). Keys are folded (``fold_name``).
HEADER_ALIASES = {"deney no": "std_order", "std no": "std_order", "calisma sirasi": "run_order",
                  "tur": "run_type", "deney adi": "exp_name", "dahil/haric": "include", "dahil": "include"}

_ASCII = str.maketrans({"ı": "i", "ç": "c", "ğ": "g", "ö": "o", "ş": "s", "ü": "u", "\u0307": None})


def fold_name(text) -> set[str]:
    """Spellings of a header or name compared without case and Turkish letters: Python's
    lower case and the Turkish one ('I' -> 'ı', 'İ' -> 'i'), each folded to ASCII
    ('Çalışma Sırası', 'CALISMA SIRASI' and 'çalışma sırası' all give 'calisma sirasi')."""
    s = " ".join(str(text).split())
    tr = s.replace("İ", "i").replace("I", "ı").lower()
    return {s.lower().translate(_ASCII), tr.translate(_ASCII)}


def same_name(a, b) -> bool:
    """True when two factor/response names read as one under ``fold_name`` ('İz' = 'iz' = 'IZ',
    'I' = 'ı', 'Sıcaklık' = 'SICAKLIK' = 'sicaklik'). Our choice: case and the Turkish letters
    are not told apart, so two columns never differ only in a way a header, a CSV opened in
    another program or the user's eye can lose. Only new or edited names are checked
    (``grids.name_problem``): a loaded file with such a pair still opens."""
    return bool(fold_name(a) & fold_name(b))


def header_key(text) -> str | None:
    """The run column a worksheet header means ('Deney No' -> 'std_order', 'run_order' ->
    'run_order', 'DAHİL' -> 'include'), or None for any other text."""
    for f in fold_name(text):
        if f in RESERVED:
            return f
        if f in HEADER_ALIASES:
            return HEADER_ALIASES[f]
    return None


def reserved_name(name) -> bool:
    """True for a name no factor or response may have: a run column, its Turkish header or a
    row key (``ROW_KEYS``)."""
    return header_key(name) is not None or any(f in ROW_KEYS for f in fold_name(name))

DESIGN_TYPES = ("full_factorial", "fractional_factorial", "plackett_burman", "ccd", "box_behnken",
                "d_optimal", "i_optimal")
MODELS = ("linear", "interaction", "quadratic")
GOALS = ("none", "maximize", "minimize", "target")
OBJECTIVES = ("", "screening", "characterization", "rsm", "robustness")
DISTRIBUTIONS = ("fixed", "normal", "uniform", "triangular")


class ProjectError(ValueError):
    """Invalid project file or project content (message is Turkish)."""


def default_design() -> dict:
    return {"type": "ccd", "variant": "ccf", "model": "quadratic", "center_points": 3, "replicates": 1,
            "randomize": True, "seed": 1, "runs": 12, "p": 1, "pb_runs": 0, "starts": 10, "objective": "",
            "fraction_p": 0, "levels": 0}


def default_fit() -> dict:
    # "models": per-response term lists for the model editor of a later version (empty: use "model")
    return {"model": "quadratic", "method": "mlr", "refine": False, "cv": "loo", "cv_groups": 7, "models": {}}


def default_optimizer() -> dict:
    # held: the sweet spot's values for the factors off the plot axes (name -> text as typed;
    # missing = the optimum or the design centre), saved since 1.6 (format 5; older files: {})
    return {"scheme": "distance", "bounds": "clip", "limits": {}, "held": {},
            "monte_carlo": {"enabled": True, "n": 10000, "seed": 1, "residual_noise": True,
                            "distributions": {}}}


def factor_levels(f: dict) -> list[str]:
    """Level texts of a categorical factor dict (``levels``; ``low``/``high`` of a dict that
    was not migrated). Not stripped: validation reports empty levels."""
    levels = f.get("levels")
    if isinstance(levels, list):
        return ["" if v is None else str(v) for v in levels]
    return ["" if f.get(k) is None else str(f.get(k)) for k in ("low", "high")]


LEVEL_REL_TOL = 1e-9   # a level written with 10 significant digits ('33.33333333') still names 100/3


def match_level(levels: list[str], value) -> str | None:
    """The level of a qualitative factor that a cell value means, or None (QA4 D6/D8). One rule
    for typing, pasting, importing and the Nicel -> Nitel switch: text equal to a level (spaces
    ignored); else a number ('1,5', '2.50', 2.5) equal to exactly one numeric level, and failing
    that within a relative ``LEVEL_REL_TOL`` of exactly one (our choice: levels made from a
    column's numbers are shown with 10 significant digits). A blank value gives None."""
    levels = [str(lv).strip() for lv in levels]
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if text in levels:
            return text
    try:
        x = parse_number(value)
    except ValueError:
        return None
    if x is None:
        return None
    numbers = []
    for lv in levels:
        try:
            v = parse_number(lv)
        except ValueError:
            continue
        if v is not None:
            numbers.append((lv, v))
    exact = [lv for lv, v in numbers if v == x]
    if len(exact) == 1:
        return exact[0]
    if exact:
        return None
    near = [lv for lv, v in numbers if abs(v - x) <= LEVEL_REL_TOL * max(abs(v), abs(x))]
    return near[0] if len(near) == 1 else None


def migrate_factor(f: dict) -> None:
    """Format 2 -> 3: a categorical factor's ``low``/``high`` become ``levels``; a continuous
    factor loses a stray ``levels`` key. In place."""
    if f.get("kind", "continuous") == "categorical":
        f["levels"] = factor_levels(f)
        f.pop("low", None)
        f.pop("high", None)
    else:
        f.pop("levels", None)


class AmbiguousNumber(ValueError):
    """A number text whose thousands/decimal separators can be read two ways (Turkish message)."""


_GROUPED_TR = re.compile(r"[+-]?\d{1,3}(?:\.\d{3})+(?:,\d+)?")   # 1.234,5  1.234.567
_GROUPED_EN = re.compile(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?")   # 1,234.5  1,234,567


def parse_number(text) -> float | None:
    """'1,5' and '1.5' -> 1.5; '' / None -> None; raises ValueError otherwise.

    Thousands separators (QA3, our choice): a number written with both separators, or with one
    of them more than once, is read when its grouping is unambiguous: '1.234,5' (Turkish) and
    '1,234.5' (English) -> 1234.5, '1.234.567' and '1,234,567' -> 1234567. Anything else with
    mixed or repeated separators ('12.34,5', '1,2,3') raises ``AmbiguousNumber`` (a ValueError
    with a Turkish message) instead of guessing. A single separator stays a decimal separator
    ('1,234' -> 1.234), as before."""
    if text is None:
        return None
    if isinstance(text, bool):
        raise ValueError(text)
    if isinstance(text, (int, float)):
        return None if isinstance(text, float) and math.isnan(text) else float(text)
    s = str(text).strip().replace("−", "-")
    if not s:
        return None
    if ("," in s and "." in s) or s.count(",") > 1 or s.count(".") > 1:
        if _GROUPED_TR.fullmatch(s):
            s = s.replace(".", "").replace(",", ".")
        elif _GROUPED_EN.fullmatch(s):
            s = s.replace(",", "")
        else:
            raise AmbiguousNumber(f"'{str(text).strip()[:40]}': binlik ve ondalık ayırıcı belirsiz; "
                                  "1234,5 veya 1.234,5 biçiminde yazın.")
    elif "," in s:
        s = s.replace(",", ".")
    v = float(s)
    if not math.isfinite(v):
        raise ValueError(text)
    return v


_WINDOWS_BAD = '<>:"/\\|?*'
_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_file_name(name: str, fallback: str = "proje", limit: int = 120) -> str:
    """``name`` as a valid Windows file name (no extension): ':' becomes ' - ', the other
    characters Windows refuses (< > " / \\ | ? * and control characters) become '-', trailing
    dots and spaces go, a device name (CON, NUL, ...) gets a '_' and the length is capped (QA3
    D8: the example's 'Örnek: ...' and names with ':' or '/' gave an invalid default)."""
    s = str(name or "").replace(":", " - ")
    s = "".join("-" if (c in _WINDOWS_BAD or ord(c) < 32) else c for c in s)
    s = " ".join(s.split())[:limit].rstrip(" .")
    if not s.strip(" .-"):
        s = fallback
    if s.split(".")[0].upper() in _DEVICE_NAMES:
        s = "_" + s
    return s


def file_error(exc: OSError, path, writing: bool | None = True) -> ProjectError:
    """A Turkish ``ProjectError`` for a failed file operation, by kind of ``OSError`` (QA3 D3:
    the English '[Errno 13] Permission denied' reached the user). ``writing`` None: unknown
    direction."""
    path = Path(path) if isinstance(path, (str, os.PathLike)) and str(path) else None
    shown = str(path) if path else "dosya"
    verb = {True: "yazılamadı", False: "okunamadı", None: "kullanılamadı"}[writing]
    if path is not None and path.is_dir():
        return ProjectError(f"Bu bir klasör, dosya değil: {shown}. Bir dosya seçin.")
    if isinstance(exc, PermissionError):
        why = ("dosya salt okunur, başka bir programda (örneğin Excel'de) açık ya da bu klasöre yazma izniniz yok"
               if writing else "erişim izni yok ya da dosya başka bir programda açık")
        return ProjectError(f"Dosya {verb}: {shown}.\nNedeni: {why}.")
    if isinstance(exc, FileNotFoundError):
        if writing:
            return ProjectError(f"Dosya {verb}: {shown}.\nKlasör veya sürücü bulunamadı (sürücü takılı değil ya "
                                "da klasör silinmiş olabilir). Başka bir klasör seçin.")
        return ProjectError(f"Dosya bulunamadı: {shown}")
    if isinstance(exc, IsADirectoryError):
        return ProjectError(f"Bu bir klasör, dosya değil: {shown}. Bir dosya seçin.")
    if getattr(exc, "errno", None) == 28:   # ENOSPC
        return ProjectError(f"Dosya {verb}: {shown}.\nDiskte yeterli boş yer yok.")
    if getattr(exc, "winerror", None) == 123 or getattr(exc, "errno", None) == 22:
        return ProjectError(f"Dosya {verb}: {shown}.\nDosya adı geçersiz (Windows şu karakterleri kabul etmez: "
                            f"{' '.join(_WINDOWS_BAD)}).")
    code = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
    return ProjectError(f"Dosya {verb}: {shown}.\nİşletim sistemi işlemi reddetti" +
                        (f" (hata kodu {code})." if code else "."))


def write_atomic(path, write) -> None:
    """Call ``write(tmp)`` for ``<path>.tmp`` and then replace ``path`` with it. On any failure
    the .tmp is removed, ``path`` is left as it was and an OSError becomes a Turkish
    ``ProjectError`` (``file_error``)."""
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        write(tmp)
        os.replace(tmp, path)
    except BaseException as e:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        if isinstance(e, OSError):
            raise file_error(e, path, writing=True) from None
        raise


def term_abbreviations(p) -> dict[str, str]:
    """Factor name -> abbreviation for model terms (model editor, coefficient chart, QA3): only non-empty abbreviations that no other
    factor shares (and that are not another factor's name), others keep the name."""
    abbr = {f["name"]: (f.get("abbr") or "").strip() for f in p.factors}
    names = set(abbr)
    count: dict[str, int] = {}
    for a in abbr.values():
        count[a] = count.get(a, 0) + 1
    return {n: a for n, a in abbr.items()
            if a and a != n and count[a] == 1 and a not in names and "*" not in a and "^" not in a}


def _problem(e: BaseException) -> str:
    """Turkish one-word kind of a low-level error (the message itself is Python's English)."""
    return {"KeyError": "eksik alan", "TypeError": "yanlış veri türü", "ValueError": "geçersiz değer",
            "IndexError": "eksik öğe", "AttributeError": "yanlış yapı",
            "OverflowError": "çok büyük sayı"}.get(type(e).__name__, "geçersiz içerik")


def _bad(where: str, what: str) -> ProjectError:
    return ProjectError(f"Proje dosyası bozuk: {where} {what}.")


def _want(value, types, where: str, what: str, optional: bool = False) -> None:
    if value is None and optional:
        return
    allowed = types if isinstance(types, tuple) else (types,)
    if (isinstance(value, bool) and bool not in allowed) or not isinstance(value, allowed):
        raise _bad(where, what)


def _int(container: dict, key: str, where: str, optional: bool = False) -> None:
    """Coerce container[key] to int in place (missing keys are left to the defaults)."""
    if key not in container or (optional and container[key] is None):
        return
    v = container[key]
    try:
        if isinstance(v, bool) or (isinstance(v, float) and not v.is_integer()):
            raise ValueError
        container[key] = int(v)
    except (TypeError, ValueError):
        raise _bad(where, f"'{key}' bir tam sayı olmalı (bulunan: {v!r})") from None


NUM = (int, float)
NUM_OR_TEXT = (int, float, str)


def _check_constraints(items, where_list: str) -> None:
    """Shape of a constraint list from a file: bounded counts and lengths, finite numbers."""
    if items is None:
        return
    _want(items, list, where_list, "kısıtlar bir liste olmalı")
    if len(items) > MAX_CONSTRAINTS:
        raise _bad(where_list, f"{len(items)} kısıt içeriyor, en çok {MAX_CONSTRAINTS} olabilir")
    for i, c in enumerate(items, 1):
        where = f"kısıt {i}"
        _want(c, dict, where, "bir nesne olmalı")
        _want(c.get("coefficients"), dict, where, "'coefficients' bir nesne olmalı")
        if len(c["coefficients"]) > 1000:
            raise _bad(where, "çok fazla katsayı içeriyor")
        for name, a in c["coefficients"].items():
            _want(name, str, where, "katsayı adı metin olmalı")
            _want(a, NUM, where, f"'{name[:60]}' katsayısı sayı olmalı")
            if not math.isfinite(a):
                raise _bad(where, f"'{name[:60]}' katsayısı sonlu bir sayı olmalı")
        _want(c.get("rhs"), NUM, where, "'rhs' sayı olmalı")
        if not math.isfinite(c["rhs"]):
            raise _bad(where, "'rhs' sonlu bir sayı olmalı")
        if c.get("type", "<=") not in CONSTRAINT_TYPES:
            raise _bad(where, "'type' '<=' veya '>=' olmalı")
        extra = [k for k in c if k not in ("coefficients", "type", "rhs")]
        if extra:
            raise _bad(where, "tanınmayan alan içeriyor")


def _num_text(v: float) -> str:
    v = float(v)
    return str(int(v)) if v == int(v) and abs(v) < 1e12 else f"{v:.6g}"


def constraint_text(c: dict, names: list[str] | None = None) -> str:
    """'A + 2 × B ≤ 10' (plain text; the caller shows it in a plain-text widget). Terms follow
    ``names`` (the factor order) and then any other key; zero coefficients are left out."""
    coefs = c.get("coefficients") or {}
    order = [n for n in (names or []) if n in coefs] + [n for n in coefs if n not in (names or [])]
    parts = []
    for n in order:
        a = float(coefs[n])
        if a == 0:
            continue
        mag = "" if abs(a) == 1 else f"{_num_text(abs(a))} × "
        sign = "−" if a < 0 else "+"
        parts.append((sign, f"{mag}{n}"))
    if not parts:
        left = "0"
    else:
        left = ("−" if parts[0][0] == "−" else "") + parts[0][1]
        left += "".join(f" {sg} {t}" for sg, t in parts[1:])
    op = "≥" if c.get("type", "<=") == ">=" else "≤"
    return f"{left} {op} {_num_text(c.get('rhs', 0))}"


def _check_types(d: dict) -> None:
    """Structural check of raw file data (``Project.from_dict``); coerces integers in place."""
    _want(d.get("name", ""), str, "'name'", "metin olmalı")
    _want(d.get("notes", ""), str, "'notes'", "metin olmalı")
    _want(d.get("example", False), bool, "'example'", "true/false olmalı")
    for key in ("factors", "responses", "worksheet"):
        _want(d.get(key, []), list, f"'{key}'", "bir liste olmalı")
    for key in ("design", "fit", "goals", "optimizer"):
        _want(d.get(key) or {}, dict, f"'{key}'", "bir nesne olmalı")
    for i, f in enumerate(d.get("factors", []), 1):
        where = f"faktör {i}"
        _want(f, dict, where, "bir nesne olmalı")
        if "name" not in f:
            raise _bad(where, "adı ('name') yok")
        _want(f["name"], str, where, "adı metin olmalı")
        _want(f.get("unit"), str, where, "birimi metin olmalı", optional=True)
        _want(f.get("abbr"), str, where, "kısaltması metin olmalı", optional=True)
        _want(f.get("kind", "continuous"), str, where, "türü metin olmalı")
        for k in ("low", "high"):
            _want(f.get(k), NUM_OR_TEXT, where, f"'{k}' sayı veya metin olmalı", optional=True)
        if "levels" in f:
            _want(f["levels"], list, where, "seviyeleri ('levels') bir liste olmalı")
            if len(f["levels"]) > MAX_LEVELS:
                raise _bad(where, f"{len(f['levels'])} seviye içeriyor, en çok {MAX_LEVELS} olabilir")
            for v in f["levels"]:
                _want(v, NUM_OR_TEXT, where, "seviyeleri sayı veya metin olmalı")
    for i, r in enumerate(d.get("responses", []), 1):
        where = f"yanıt {i}"
        _want(r, dict, where, "bir nesne olmalı")
        if "name" not in r:
            raise _bad(where, "adı ('name') yok")
        _want(r["name"], str, where, "adı metin olmalı")
        _want(r.get("unit"), str, where, "birimi metin olmalı", optional=True)
        _want(r.get("abbr"), str, where, "kısaltması metin olmalı", optional=True)
        _want(r.get("derived", False), bool, where, "'derived' true/false olmalı")
        _want(r.get("formula"), str, where, "formülü ('formula') metin olmalı", optional=True)
        if len(r.get("formula") or "") > MAX_FORMULA:
            raise _bad(where, f"formülü {MAX_FORMULA} karakterden uzun")
    design = d.get("design") or {}
    for k in ("center_points", "replicates", "runs", "p", "pb_runs", "starts", "fraction_p", "levels"):
        _int(design, k, "tasarım ayarı")
    _check_constraints(design.get("constraints"), "tasarım ayarı")   # format 1-3 location
    _check_constraints(d.get("constraints"), "'constraints'")
    _int(design, "seed", "tasarım ayarı", optional=True)
    _want(design.get("randomize", True), bool, "tasarım ayarı", "'randomize' true/false olmalı")
    for k in ("type", "model", "variant", "objective", "imported"):
        _want(design.get(k, ""), str, "tasarım ayarı", f"'{k}' metin olmalı")
    dr = d.get("design_result")
    _want(dr, dict, "'design_result'", "bir nesne olmalı", optional=True)
    for k in ("diagnostics", "info", "request"):
        _want((dr or {}).get(k), dict, "'design_result'", f"'{k}' bir nesne olmalı", optional=True)
    # diagnostics are shown in the Tasarım page and the report: numbers, true/false or null only
    for k, v in ((dr or {}).get("diagnostics") or {}).items():
        _want(v, (int, float, bool), "'design_result'", f"tasarım değerlendirmesi '{k}' sayı olmalı", optional=True)
    # info holds text and lists too (generators, defining relation) that are never displayed;
    # the displayed key must be a number
    _want(((dr or {}).get("info") or {}).get("resolution"), NUM, "'design_result'",
          "'resolution' sayı olmalı", optional=True)
    for i, row in enumerate(d.get("worksheet", []), 1):
        where = f"çalışma tablosu satır {i}"
        _want(row, dict, where, "bir nesne olmalı")
        for k in ("run_order", "std_order"):
            _int(row, k, where)
        _want(row.get("include", True), bool, where, "'include' true/false olmalı")
        _want(row.get("exp_name"), str, where, "'exp_name' metin olmalı", optional=True)
        _want(row.get("excluded_for", []), list, where, "'excluded_for' bir liste olmalı")
        if len(row.get("excluded_for") or []) > MAX_EXCLUDED_FOR:
            raise _bad(where, "'excluded_for' çok uzun")
        for name in row.get("excluded_for") or []:
            _want(name, str, where, "'excluded_for' yanıt adlarından oluşmalı")
        for k, v in row.items():
            if k not in ("include", "excluded_for"):
                _want(v, NUM_OR_TEXT, where, f"'{k}' değeri sayı, metin veya boş olmalı", optional=True)
    fit = d.get("fit") or {}
    _int(fit, "cv_groups", "model ayarı")
    _int(fit, "n_components", "model ayarı", optional=True)
    _want(fit.get("refine", False), bool, "model ayarı", "'refine' true/false olmalı")
    _want(fit.get("refine_tolerance", 0.0), NUM, "model ayarı", "'refine_tolerance' sayı olmalı")
    for k in ("model", "method", "cv"):
        _want(fit.get(k, ""), str, "model ayarı", f"'{k}' metin olmalı")
    _want(fit.get("models") or {}, dict, "model ayarı", "'models' bir nesne olmalı")
    # term lists are size-checked here, before anything parses them (a crafted A^1000 or a huge
    # list would otherwise hang the hierarchy check); unknown factors are reported at fit time
    from doe.terms import MAX_DEGREE, MAX_TERMS, TermError, check_term_text

    for name, terms in (fit.get("models") or {}).items():
        _want(terms, list, "model ayarı", f"'{name}' terimleri bir liste olmalı")
        if len(terms) > MAX_TERMS:
            raise _bad("model ayarı", f"'{str(name)[:60]}' modelinde {len(terms)} terim var, en çok {MAX_TERMS} olabilir")
        for t in terms:
            _want(t, str, "model ayarı", f"'{name}' terimleri metin olmalı")
            try:
                check_term_text(t)
            except TermError:
                raise _bad("model ayarı", f"'{str(name)[:60]}' modelinde çok uzun veya {MAX_DEGREE}. dereceden "
                                          "yüksek (kübikten büyük) ya da üssü geçersiz bir terim var") from None
    for name, g in (d.get("goals") or {}).items():
        where = f"'{name}' hedefi"
        _want(g, dict, where, "bir nesne olmalı")
        for k in ("low", "target", "high", "weight"):
            _want(g.get(k), NUM, where, f"'{k}' sayı olmalı", optional=True)
        _want(g.get("critical", False), bool, where, "'critical' true/false olmalı")
        _want(g.get("goal", "none"), str, where, "'goal' metin olmalı")
    opt = d.get("optimizer") or {}
    _want(opt.get("limits") or {}, dict, "optimizasyon", "'limits' bir nesne olmalı")
    for name, lim in (opt.get("limits") or {}).items():
        _want(lim, dict, f"'{name}' sınırları", "bir nesne olmalı")
        for k in ("lower", "upper", "fixed"):
            _want(lim.get(k), NUM_OR_TEXT, f"'{name}' sınırları", f"'{k}' sayı olmalı", optional=True)
    _want(opt.get("held") or {}, dict, "optimizasyon", "'held' bir nesne olmalı")
    for name, v in (opt.get("held") or {}).items():
        _want(v, str, f"'{name}' sabit değeri", "metin olmalı")
        if len(v) > MAX_HELD_TEXT:
            raise _bad(f"'{str(name)[:60]}' sabit değeri", f"{MAX_HELD_TEXT} karakterden uzun")
    mc = opt.get("monte_carlo") or {}
    _want(mc, dict, "Monte Carlo", "bir nesne olmalı")
    _int(mc, "n", "Monte Carlo")
    _int(mc, "seed", "Monte Carlo", optional=True)
    for k in ("enabled", "residual_noise"):
        _want(mc.get(k, True), bool, "Monte Carlo", f"'{k}' true/false olmalı")
    _want(mc.get("distributions") or {}, dict, "Monte Carlo", "'distributions' bir nesne olmalı")
    for name, dist in (mc.get("distributions") or {}).items():
        _want(dist, dict, f"'{name}' dağılımı", "bir nesne olmalı")
        for k in ("sd", "half_width", "low", "high"):
            _want(dist.get(k), NUM, f"'{name}' dağılımı", f"'{k}' sayı olmalı", optional=True)


MAX_HELD_TEXT = 200          # characters of a held value (a number or a level text; file check)
MAX_EXCLUDED_FOR = 10_000   # names in a row's excluded_for list (file check; responses are far fewer)


def formula_message(e) -> str:
    """Turkish text of a ``doe.formula.FormulaError`` (its ``code`` and ``detail``)."""
    d = str(getattr(e, "detail", ""))[:60]
    return {"empty": "formül boş",
            "too_long": f"formül {MAX_FORMULA} karakterden uzun",
            "too_deep": "parantezler veya eksi işaretleri çok derin iç içe",
            "syntax": f"formül okunamadı ('{d}' kısmında); yalnızca sayılar, adlar, + - * / ve parantez kullanılabilir",
            "unknown": f"'{d}' bir faktör veya yanıt değil",
            "qualitative": f"'{d}' nitel bir faktör; formülde yalnızca sayısal değerler kullanılabilir",
            "cycle": f"formül '{d}' üzerinden kendisine dayanıyor (döngü)",
            "input": f"formülü hatalı olan türetilmiş yanıtı ('{d}') kullanıyor",
            }.get(getattr(e, "code", ""), "formül geçersiz")


def rename_in(d: dict, renames: dict) -> None:
    """Rename the keys of ``d`` all at once (old -> new by position in the item table, never by
    looking a name up again): swapping two names moves both entries, and an entry left under a
    new name by an earlier edit is replaced, so no value can land in another item's place."""
    moved = {old: d.pop(old) for old in renames if old in d}
    for new in renames.values():
        if new not in renames:
            d.pop(new, None)
    d.update({renames[old]: value for old, value in moved.items()})


def strip_names(p: "Project") -> dict[str, str]:
    """Load-time migration: factor and response names lose leading/trailing spaces (an older
    file or a hand edit could keep 'Temp ', which every engine call already strips, so the
    worksheet key and the model disagreed). The old -> new map is built by position in the item
    tables and applied with ``rename_in`` wherever a name is a key or a reference: worksheet
    columns, ``excluded_for``, ``fit.models`` (keys; terms are read stripped anyway), formulas,
    goals, optimiser limits, held values and Monte Carlo distributions, constraint coefficients.
    Our choice for a strip that would collide (with another name, a name given twice, a
    reserved row key or another column of the worksheet): that name keeps its spaces, nothing
    is merged or lost, and ``validate_factors`` / ``validate_responses`` report the duplicate
    as they did before. Returns the map (empty: nothing changed)."""
    items = p.factors + p.responses
    names = [it.get("name") for it in items]
    taken = set(RESERVED) | set(ROW_KEYS) | set(names) | {k for row in p.worksheet for k in row}
    renames: dict[str, str] = {}
    for it, old in zip(items, names):
        new = old.strip()
        if new == old or not new or new in taken or names.count(old) > 1:
            continue
        renames[old] = new
        taken.add(new)
        it["name"] = new
    if not renames:
        return renames
    for row in p.worksheet:
        rename_in(row, renames)
        if row.get("excluded_for"):
            row["excluded_for"] = [renames.get(n, n) for n in row["excluded_for"]]
    for d in (p.fit.get("models"), p.goals, p.optimizer.get("limits"), p.optimizer.get("held"),
              p.optimizer["monte_carlo"].get("distributions"),
              *(c.get("coefficients") for c in p.constraints if isinstance(c, dict))):
        if isinstance(d, dict):
            rename_in(d, renames)
    if any((r.get("formula") or "").strip() for r in p.responses):
        from doe.formula import rename_formula   # lazy: doe imports numpy

        for r in p.responses:
            if (r.get("formula") or "").strip():
                r["formula"] = rename_formula(r["formula"], renames)
    return renames


def migrate_row(row: dict, index: int | None) -> None:
    """Give a worksheet row the format-2 keys it lacks: ``exp_name`` "N<std_order>" (or
    "N<index>") and ``include`` true."""
    if row.get("exp_name") is None:
        n = row.get("std_order") if isinstance(row.get("std_order"), int) else index
        row["exp_name"] = f"N{n}" if n is not None else ""
    row.setdefault("include", True)


class Project:
    def __init__(self) -> None:
        self.name = "Yeni proje"
        self.notes = ""
        self.factors: list[dict] = []
        self.responses: list[dict] = []
        self.design: dict = default_design()
        self.design_result: dict | None = None
        self.worksheet: list[dict] = []
        self.fit: dict = default_fit()
        self.goals: dict = {}
        self.optimizer: dict = default_optimizer()
        self.constraints: list[dict] = []
        self.example = False

    # --- names ---------------------------------------------------------------
    @property
    def factor_names(self) -> list[str]:
        return [f["name"] for f in self.factors]

    @property
    def response_names(self) -> list[str]:
        return [r["name"] for r in self.responses]

    def unit(self, name: str) -> str:
        for item in self.factors + self.responses:
            if item["name"] == name:
                return item.get("unit", "") or ""
        return ""

    def label(self, name: str) -> str:
        u = self.unit(name)
        return f"{name} ({u})" if u else name

    # --- validation (Turkish messages) ---------------------------------------
    def validate_factors(self) -> list[str]:
        errors: list[str] = []
        if not self.factors:
            errors.append("En az bir faktör tanımlayın.")
        seen: set[str] = set()
        for i, f in enumerate(self.factors, 1):
            name = (f.get("name") or "").strip()
            where = f"Faktör {i}" + (f" ({name})" if name else "")
            if not name:
                errors.append(f"{where}: ad boş olamaz.")
            elif name in RESERVED + ROW_KEYS:   # Turkish headers: new names only (grids; QA4 review C2)
                errors.append(f"{where}: '{name}' ayrılmış bir sütun adı, başka bir ad seçin.")
            elif any(c in name for c in "*^,"):
                errors.append(f"{where}: ad '*', '^' veya ',' içeremez.")
            elif name in seen:
                errors.append(f"{where}: bu ad birden fazla kez kullanılmış.")
            seen.add(name)
            if f.get("kind", "continuous") == "categorical":
                levels = [v.strip() for v in factor_levels(f)]
                if len(levels) < 2 or any(not v for v in levels):
                    errors.append(f"{where}: nitel faktörün en az iki seviyesini girin (boş seviye olamaz).")
                elif len(set(levels)) != len(levels):
                    errors.append(f"{where}: seviyeler birbirinden farklı olmalı.")
                elif len(levels) > MAX_LEVELS:
                    errors.append(f"{where}: en çok {MAX_LEVELS} seviye girilebilir.")
            else:
                try:
                    lo, hi = parse_number(f.get("low")), parse_number(f.get("high"))
                except ValueError:
                    errors.append(f"{where}: alt ve üst değer sayı olmalı.")
                    continue
                if lo is None or hi is None:
                    errors.append(f"{where}: alt ve üst değeri girin.")
                elif not hi > lo:
                    errors.append(f"{where}: üst değer alt değerden büyük olmalı.")
        return errors

    def validate_constraints(self) -> list[str]:
        """Turkish problems of the constraints against the current factors (empty: usable)."""
        errors: list[str] = []
        kinds = {f.get("name"): f.get("kind", "continuous") for f in self.factors}
        if len(self.constraints) > MAX_CONSTRAINTS:
            errors.append(f"En çok {MAX_CONSTRAINTS} kısıt girilebilir.")
        for i, c in enumerate(self.constraints, 1):
            coefs = c.get("coefficients") or {}
            unknown = [n for n, a in coefs.items() if a and n not in kinds]
            qual = [n for n, a in coefs.items() if a and kinds.get(n) == "categorical"]
            if unknown:
                errors.append(f"Kısıt {i}: tanımlı olmayan faktör: {', '.join(unknown)}.")
            if qual:
                errors.append(f"Kısıt {i}: nitel faktör kısıtta kullanılamaz: {', '.join(qual)}.")
            if not any(a and n in kinds for n, a in coefs.items()):
                errors.append(f"Kısıt {i}: en az bir faktörün katsayısı sıfırdan farklı olmalı.")
        return errors

    def engine_constraints(self) -> list[dict]:
        """The constraints in the engine's format: zero coefficients and coefficients of factors
        that no longer exist dropped (``validate_constraints`` reports the latter)."""
        names = set(self.factor_names)
        return [{"coefficients": {n: float(a) for n, a in (c.get("coefficients") or {}).items()
                                  if a and n in names},
                 "type": c.get("type", "<="), "rhs": float(c.get("rhs", 0))} for c in self.constraints]

    def validate_responses(self) -> list[str]:
        errors: list[str] = []
        seen = set(self.factor_names)
        for i, r in enumerate(self.responses, 1):
            name = (r.get("name") or "").strip()
            where = f"Yanıt {i}" + (f" ({name})" if name else "")
            if not name:
                errors.append(f"{where}: ad boş olamaz.")
            elif name in RESERVED + ROW_KEYS:
                errors.append(f"{where}: '{name}' ayrılmış bir sütun adı, başka bir ad seçin.")
            elif name in seen:
                errors.append(f"{where}: bu ad bir faktörde veya başka bir yanıtta kullanılmış.")
            seen.add(name)
        return errors

    def formula_errors(self) -> list[str]:
        """``formula_problems`` as Turkish lines (Yanıtlar grid, Analiz warnings). Not part of
        ``validate_responses``: a broken formula empties its own column and never blocks the
        wizard or a table import."""
        return [f"'{name}' formülü: {problem}." for name, problem in self.formula_problems().items()]

    def engine_factors(self) -> list[dict]:
        """Factor dicts in the engine's format (``FactorSet.from_dicts``)."""
        errors = self.validate_factors()
        if errors:
            raise ProjectError("\n".join(errors))
        out = []
        for f in self.factors:
            if f.get("kind", "continuous") == "categorical":
                out.append({"name": f["name"].strip(), "kind": "categorical",
                            "levels": [v.strip() for v in factor_levels(f)]})
            else:
                out.append({"name": f["name"].strip(), "low": parse_number(f["low"]),
                            "high": parse_number(f["high"])})
        return out

    # --- worksheet -------------------------------------------------------------
    def sync_worksheet_columns(self, removed=()) -> None:
        """Add empty columns for new responses; drop the columns of the factors and responses
        named in ``removed`` (deleted items). Any other column that is no longer a factor or a
        response is dropped only when it holds no value: a rename path that forgot a column
        can then never delete data (QA4 D1)."""
        keep = set(RESERVED) | set(ROW_KEYS) | set(self.factor_names) | set(self.response_names)
        removed = set(removed) - keep
        stale = {k for row in self.worksheet for k in row if k not in keep}
        empty = {k for k in stale if all(row.get(k) is None for row in self.worksheet)}
        drop = (stale & removed) | empty
        for i, row in enumerate(self.worksheet, 1):
            for name in self.response_names:
                row.setdefault(name, None)
            migrate_row(row, i)
            for key in [k for k in row if k in drop]:
                del row[key]

    def worksheet_columns(self) -> list[str]:
        return list(RESERVED) + self.factor_names + self.response_names

    def included_rows(self) -> list[dict]:
        """Rows the fit uses (``include`` true; a missing key counts as included)."""
        return [r for r in self.worksheet if r.get("include", True) is not False]

    @staticmethod
    def excluded_for(row: dict, response: str) -> bool:
        """True when ``row`` leaves ``response``'s model only (``excluded_for``)."""
        names = row.get("excluded_for")
        return bool(names) and response in names

    def response_rows(self, response: str) -> list[dict]:
        """Rows the fit of ``response`` uses: included, and not excluded for that response."""
        return [r for r in self.included_rows() if not self.excluded_for(r, response)]

    # --- derived responses (format 5) --------------------------------------------
    def derived_formulas(self) -> dict[str, str]:
        """Response name -> formula of every derived response (a non-empty ``formula``)."""
        return {r["name"]: r["formula"] for r in self.responses
                if isinstance(r.get("formula"), str) and r["formula"].strip()}

    def _formula_inputs(self) -> tuple[set, set]:
        qualitative = {f.get("name") for f in self.factors if f.get("kind", "continuous") == "categorical"}
        return set(self.factor_names) | set(self.response_names), qualitative

    def formula_problems(self) -> dict[str, str]:
        """Turkish problem per derived response whose formula cannot be used (unknown or
        qualitative name, syntax, cycle); nothing changes."""
        formulas = self.derived_formulas()
        if not formulas:
            return {}
        from doe.formula import derived_order   # lazy: doe imports numpy (start-up time)

        known, qualitative = self._formula_inputs()
        return {n: formula_message(e) for n, e in derived_order(formulas, known, qualitative)[1].items()}

    def recompute_derived(self) -> dict[str, str]:
        """Compute every derived column of the worksheet from its formula (in place) and return
        the Turkish problems (``formula_problems``; such a column is emptied, never left stale).
        A text or empty input cell gives an empty result; so does a division by zero. Projects
        without a formula return at once (no import, no work)."""
        formulas = self.derived_formulas()
        if not formulas:
            return {}
        from doe.formula import evaluate

        def value(row: dict, name: str):
            v = row.get(name)
            if isinstance(v, float):
                return v if math.isfinite(v) else None
            try:
                x = parse_number(v)
            except (ValueError, OverflowError):   # text, or an int too large for a float (10**400)
                return None
            return x if x is None or math.isfinite(x) else None

        known, qualitative = self._formula_inputs()
        problems = evaluate(formulas, self.worksheet, value, known, qualitative)
        return {n: formula_message(e) for n, e in problems.items()}

    def filled_count(self, response: str) -> int:
        return sum(1 for r in self.worksheet if r.get(response) is not None)

    def numeric_values(self, response: str) -> list[float]:
        """Numeric values of ``response`` in the rows its fit uses (``response_rows``)."""
        out = []
        for r in self.response_rows(response):
            try:
                v = parse_number(r.get(response))
            except ValueError:
                continue
            if v is not None:
                out.append(v)
        return out

    def numeric_count(self, response: str) -> int:
        """Values ``engine.fit_all`` can use for ``response`` (it needs at least 2)."""
        return len(self.numeric_values(response))

    # --- (de)serialisation -------------------------------------------------------
    def to_dict(self) -> dict:
        return copy.deepcopy({
            "format": FORMAT, "format_version": FORMAT_VERSION, "app_version": __version__,
            "name": self.name, "notes": self.notes, "example": self.example,
            "factors": self.factors, "responses": self.responses, "design": self.design,
            "design_result": self.design_result, "worksheet": self.worksheet, "fit": self.fit,
            "goals": self.goals, "optimizer": self.optimizer, "constraints": self.constraints,
        })

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        """Build a project from file data. Every field is type-checked (integers coerced);
        anything malformed raises ProjectError with a Turkish message, never another error."""
        if not isinstance(d, dict) or d.get("format") != FORMAT:
            raise ProjectError(f"Bu dosya bir {APP_NAME} proje dosyası (.doeproj) değil.")
        version = d.get("format_version", 0)
        if isinstance(version, float) and version.is_integer():
            version = int(version)
        if isinstance(version, bool) or not isinstance(version, int):
            raise ProjectError("Proje dosyası bozuk: 'format_version' bir tam sayı olmalı.")
        if version > FORMAT_VERSION:
            raise ProjectError(f"Bu proje daha yeni bir {APP_NAME} sürümüyle kaydedilmiş.")
        try:
            d = copy.deepcopy(d)
            _check_types(d)
            return cls._from_checked(d, version)
        except ProjectError:
            raise
        except (TypeError, ValueError, KeyError, AttributeError, IndexError, ArithmeticError) as e:
            # the Python exception text is English ("invalid literal for int() ..."): never shown
            raise ProjectError(f"Proje dosyası bozuk veya eksik bilgi içeriyor ({_problem(e)}).") from None

    @classmethod
    def _from_checked(cls, d: dict, version: int = FORMAT_VERSION) -> "Project":
        p = cls()
        p.name = d.get("name", p.name)
        p.notes = d.get("notes", "")
        p.example = bool(d.get("example", False))
        p.factors = list(d.get("factors", []))
        for f in p.factors:  # format 2 -> 3
            if isinstance(f, dict):
                migrate_factor(f)
        p.responses = list(d.get("responses", []))
        for r in p.responses:   # format 5 fields: an empty formula / exclusion list is dropped
            if isinstance(r, dict) and not (r.get("formula") or "").strip():
                r.pop("formula", None)
        p.design = {**default_design(), **(d.get("design") or {})}
        old = p.design.pop("constraints", None)  # format 1-3 -> 4
        p.constraints = list(d["constraints"] if "constraints" in d else old or [])
        p.design_result = d.get("design_result")
        p.worksheet = list(d.get("worksheet", []))
        response_names = {r.get("name") for r in p.responses if isinstance(r, dict)}
        for i, row in enumerate(p.worksheet, 1):  # format 1 -> 2
            migrate_row(row, i)
            if isinstance(row, dict) and "excluded_for" in row:
                # only names of existing responses, once each (a hand-edited file); empty: dropped
                kept = list(dict.fromkeys(n for n in row["excluded_for"] if n in response_names))
                if kept:
                    row["excluded_for"] = kept
                else:
                    del row["excluded_for"]
        p.fit = {**default_fit(), **(d.get("fit") or {})}
        p.goals = dict(d.get("goals", {}))
        opt = default_optimizer()
        opt.update(d.get("optimizer") or {})
        if version < 6 and isinstance(opt.get("scheme"), str) and (
                hashlib.sha256(opt["scheme"].strip().lower().encode("utf-8")).hexdigest()
                == OLD_DEFAULT_SCHEME_SHA256):
            opt["scheme"] = "distance"   # format 5 -> 6: the default scheme was renamed
        opt["monte_carlo"] = {**default_optimizer()["monte_carlo"], **(opt.get("monte_carlo") or {})}
        p.optimizer = opt
        p._check_choices()
        strip_names(p)          # 'Temp ' -> 'Temp' everywhere the name is used
        # held values of factors that are gone, or empty ones, are dropped (a hand-edited file)
        names = set(p.factor_names)
        opt["held"] = {n: v for n, v in (opt.get("held") or {}).items() if n in names and v.strip()}
        p.recompute_derived()   # a file edited by hand cannot carry stale derived values
        return copy.deepcopy(p)

    def _check_choices(self) -> None:
        """Reject unknown option values from a file (Turkish error instead of a later crash
        or untrusted text reaching the UI)."""
        checks = [("tasarım türü", self.design.get("type"), DESIGN_TYPES),
                  ("deney amacı", self.design.get("objective", ""), OBJECTIVES),
                  ("tasarım modeli", self.design.get("model"), MODELS),
                  ("CCD türü", self.design.get("variant"), ("ccc", "ccf", "cci")),
                  ("model", self.fit.get("model"), MODELS),
                  ("uydurma yöntemi", self.fit.get("method"), ("mlr", "pls")),
                  ("çapraz doğrulama", self.fit.get("cv"), ("loo", "kfold")),
                  ("istenebilirlik şeması", self.optimizer.get("scheme"), ("distance", "derringer")),
                  ("sınır yöntemi", self.optimizer.get("bounds"), ("clip", "penalty"))]
        for name, g in (self.goals or {}).items():
            checks.append((f"'{name}' hedef türü", (g or {}).get("goal", "none"), GOALS))
        for name, d in (self.optimizer["monte_carlo"].get("distributions") or {}).items():
            checks.append((f"'{name}' dağılımı", (d or {}).get("type", "fixed"), DISTRIBUTIONS))
        for f in self.factors:
            checks.append((f"'{f.get('name')}' faktör türü", f.get("kind", "continuous"), ("continuous", "categorical")))
        for label, value, allowed in checks:
            if value not in allowed:
                raise ProjectError(f"Proje dosyasında geçersiz {label}: {value!r}. "
                                   f"Geçerli değerler: {', '.join(allowed)}.")
        if not all(isinstance(x, dict) for x in self.factors + self.responses + self.worksheet):
            raise ProjectError("Proje dosyası bozuk: faktör, yanıt veya tablo satırı biçimi hatalı.")

    def save(self, path: str | Path) -> None:
        """Write the project: to ``<name>.tmp`` first, then replace the file, so a failed save
        leaves the previous file untouched and no .tmp behind (QA3 D3). Errors are Turkish
        ``ProjectError``s (``file_error``)."""
        path = Path(path)
        text = json.dumps(self.to_dict(), indent=2, ensure_ascii=False, allow_nan=False)
        write_atomic(path, lambda tmp: tmp.write_text(text + "\n", encoding="utf-8"))

    @classmethod
    def load(cls, path: str | Path) -> "Project":
        try:
            # utf-8-sig: a file saved by an editor that adds a BOM still opens (QA3 extra)
            data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ProjectError("Proje dosyası okunamadı: dosya bozuk veya JSON değil.") from None
        except OSError as e:
            raise file_error(e, path, writing=False) from None
        return cls.from_dict(data)

    def __copy__(self):
        return Project.from_dict(self.to_dict())
