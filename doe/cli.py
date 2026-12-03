"""Command line: ``python -m doe design|designs|fit|optimize`` (JSON config in, CSV/JSON out).

design   --config design.json --out design.csv [--info design_info.json]
designs  --config designs.json --out candidates.json
fit      --config fit.json --data data.csv --out model.json
optimize --model model.json --config optimize.json --out result.json

All factor values in files are natural units; coding happens inside.

``designs`` compares the candidate designs for a study objective
(``{"factors": [...], "objective": "rsm", "options": {...}}``, see ``doe.design.select``).
Categorical factors: ``{"name": "Solvent", "kind": "categorical", "levels": ["A", "B", "C"]}``
with 2 or more levels; a factor of k > 2 levels enters the model as k - 1 sum-to-zero
contrast columns (``doe.terms``); its ``fit`` output then adds ``column_names``, ``level_effects``
and ``reference_coefficients`` (effect, SE, CI and p of the first level). ``fit`` reads an optional ``include`` column: rows marked excluded (0, false, no, excl,
hariç) are left out of the fit; an empty cell means included. An optional ``models`` key
(``{"Yield": ["Temperature", "Time", "Temperature*Time"]}``) gives a response its own term
list (hand-reduced model); other responses use ``model``.

Derived responses: an optional ``derived`` key (``{"Ratio": "[Yield] / [Purity] * 100"}``, the
``doe.formula`` syntax: numbers, ``[name]`` or a one-word name, ``+ - * /``, parentheses) computes
a listed response from the factor and response columns before the fit; the data needs no column
for it (a column of that name is replaced). Per-response exclusions: an optional ``exclude`` key
(``{"Yield": [3, 7]}``, 1-based data rows as in ``excluded_rows``) leaves those runs out of that
response's fit only; the output repeats it as ``excluded_for``. A derived response is computed
from the measured values whether or not one of its inputs is excluded for its own response.

Linear constraints on quantitative factors, natural units (``doe.constraints``):
``[{"coefficients": {"Temperature": 1, "Time": 2}, "type": "<=", "rhs": 100}]``, in the
``design`` request (``design``), in ``options`` (``designs``) and as a top-level
``constraints`` key of the optimise config (``optimize``: the optimum and every start lie
inside them; Monte Carlo samples outside them count as failures). Malformed constraints
exit with code 2.

Input checking: every config value is type-checked before it is used, and sizes are capped
(``doe.limits``: runs, centre points, replicates, candidate points, starts, Monte Carlo
samples), so a malformed or oversized config exits with code 2 and one ``error:`` line, never a
traceback, a MemoryError or a hang. A number written as text (``"cv_groups": "5"``) is accepted
wherever a number is read, as 1.5.0 did (our choice, ``doe.limits``); a count must be integral,
and a bool, a non-numeric or a non-finite text exits with code 2. Constraint coefficients and
right-hand sides stay strict numbers (they never accepted text). Our choice for anything the checks miss: a last-resort
handler prints ``error: internal error (...)`` and exits with code 3, so a real bug is not
disguised as an input error; set ``DOE_TRACEBACK=1`` to see the traceback instead.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

from doe.constraints import lhs_value, to_coded, validate
from doe.design import build_design
from doe.design.select import candidate_designs
from doe.factors import FactorSet
from doe.fit import backward_eliminate, fit_response
from doe.fit.model import ResponseModel
from doe.limits import check_int, check_list, check_number, check_object, check_text
from doe.optimize import Goal, optimize, probability_of_failure
from doe.terms import expand_model


class CLIError(ValueError):
    pass


def _clean(obj):
    """Make JSON strict: NaN/inf -> null, numpy -> python."""
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return _clean(obj.tolist())
    if isinstance(obj, np.generic):
        obj = obj.item()
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    return obj


def _read_json(path: str) -> dict:
    """A JSON object from ``path`` (a list or a bare value at the top is an error)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise CLIError(f"file not found: {path}") from None
    except (OSError, UnicodeDecodeError) as e:
        raise CLIError(f"{path}: cannot read ({e})") from None
    except json.JSONDecodeError as e:
        raise CLIError(f"{path}: invalid JSON ({e})") from None
    if not isinstance(data, dict):
        raise CLIError(f"{path}: expected a JSON object {{...}} at the top, got {type(data).__name__}")
    return data


def _ensure_parent(path: str) -> None:
    """Create missing parent directories of an output path (``--out``/``--info``)."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)


def _write_json(path: str, data) -> None:
    _ensure_parent(path)
    Path(path).write_text(json.dumps(_clean(data), indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _read_csv(path: str) -> list[dict]:
    try:
        with open(path, newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    except FileNotFoundError:
        raise CLIError(f"file not found: {path}") from None


INCLUDE_TRUE = ("1", "1.0", "true", "yes", "y", "incl", "included", "dahil", "evet", "e")
INCLUDE_FALSE = ("0", "0.0", "false", "no", "n", "excl", "excluded", "hariç", "haric", "hayır", "hayir", "h")


_INCLUDE_FOLD = str.maketrans("İIıÇçĞğÖöŞşÜü", "iiiCcGgOoSsUu")
_INCLUDE_TRUE_F = frozenset(w.translate(_INCLUDE_FOLD).lower() for w in INCLUDE_TRUE)
_INCLUDE_FALSE_F = frozenset(w.translate(_INCLUDE_FOLD).lower() for w in INCLUDE_FALSE)


def include_flag(v) -> bool:
    """Value of an ``include`` cell: empty/None -> True; 1/0, true/false, yes/no, incl/excl,
    dahil/hariç (any case). Anything else is an error, not a silent guess."""
    if v is None or isinstance(v, bool):
        return True if v is None else v
    if isinstance(v, (int, float)):
        if v in (0, 1):
            return bool(v)
        raise CLIError(f"include: {v!r} is not 0/1")
    # Fold Turkish casing before lower(): str.lower() turns 'İ' into 'i' + U+0307, so "HARİÇ"
    # and "DAHİL" (Caps Lock on a Turkish keyboard) would be refused. Fold to ASCII too.
    s = str(v).strip().translate(_INCLUDE_FOLD).lower()
    if s == "" or s in _INCLUDE_TRUE_F:
        return True
    if s in _INCLUDE_FALSE_F:
        return False
    raise CLIError(f"include: {v!r} is not one of 1/0, true/false, yes/no, incl/excl")


def _num(v) -> float:
    if v is None or str(v).strip() == "":
        return float("nan")
    return float(v)


# --- design -------------------------------------------------------------------

def cmd_design(args) -> dict:
    cfg = _read_json(args.config)
    fs = FactorSet.from_dicts(cfg["factors"])
    request = cfg.get("design") or {}
    design, diag = build_design(fs, request)
    natural = fs.to_natural(design.coded)
    _ensure_parent(args.out)
    with open(args.out, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["run_order", "std_order", "run_type", *fs.names])
        for i in range(design.n_runs):
            w.writerow([int(design.run_order[i]), int(design.std_order[i]), design.run_type[i],
                        *[_fmt(v) for v in natural[i]]])
    info = {"factors": fs.to_dicts(), "request": request, "design": design.info, "diagnostics": diag,
            "coded": design.coded}
    if args.info:
        _write_json(args.info, info)
    return {"runs": design.n_runs, "out": args.out, "diagnostics": diag}


# --- designs ------------------------------------------------------------------

def cmd_designs(args) -> dict:
    cfg = _read_json(args.config)
    fs = FactorSet.from_dicts(cfg["factors"])
    res = candidate_designs(fs, cfg.get("objective", "rsm"), cfg.get("options"))
    _write_json(args.out, res)
    return {"recommended": res["recommended"],
            "candidates": {c["key"]: {"group": c["group"], "total_runs": c["total_runs"],
                                      "df_residual": c["df"]["residual"], "power": c["power"]}
                           for c in res["candidates"]},
            "skipped": [s["key"] for s in res["skipped"]]}


def _fmt(v):
    if isinstance(v, float):
        return repr(round(v, 12))
    return v


# --- fit ------------------------------------------------------------------

def response_terms(models, responses: list, fs: FactorSet, default_terms: list) -> dict:
    """Terms per response: ``models`` maps a response to its own term list (term strings as in
    ``doe.terms``, e.g. ``["A", "B", "A*B", "A^2"]``; the constant is added unless ``"-1"``);
    a response without an entry (or with an empty list) uses ``default_terms`` (the ``model``
    key). A ``models`` key that is not a response is an error (a typo would otherwise fit the
    full model silently)."""
    models = models or {}
    if not isinstance(models, dict):
        raise CLIError("models: expected an object {response: [terms]}")
    unknown = [k for k in models if k not in responses]
    if unknown:
        raise CLIError(f"models: {unknown} are not responses")
    out = {}
    for resp in responses:
        items = models.get(resp)
        if items:
            if not isinstance(items, list) or not all(isinstance(t, str) for t in items):
                raise CLIError(f"models[{resp!r}]: expected a list of term strings")
            out[resp] = expand_model(items, len(fs), fs.names, fs.qual)
        else:
            out[resp] = default_terms
    return out


def _responses(cfg: dict) -> list[str]:
    resp = cfg["responses"]
    if not isinstance(resp, list) or not resp or not all(isinstance(r, str) and r for r in resp):
        raise CLIError("responses: expected a non-empty list of response names")
    return resp


def _fit_settings(cfg: dict) -> tuple:
    """(method, cv, cv groups, n_components, refine tolerance), type-checked."""
    method = check_text(cfg.get("method", "mlr"), "method")
    cv = check_text(cfg.get("cv", "loo"), "cv")
    groups = check_int(cfg.get("cv_groups", 7), "cv_groups")
    n_comp = cfg.get("n_components")
    if n_comp is not None:
        n_comp = check_int(n_comp, "n_components")
    tol = check_number(cfg.get("refine_tolerance", 0.0), "refine_tolerance")
    return method, cv, groups, n_comp, tol


def derived_formulas(spec, responses: list) -> dict:
    """The ``derived`` key: ``{response: formula}`` (``doe.formula`` name syntax). Every key must
    be one of ``responses`` (a typo would otherwise fit nothing silently) and every formula a
    text."""
    spec = check_object(spec, "derived")
    unknown = [k for k in spec if k not in responses]
    if unknown:
        raise CLIError(f"derived: {unknown} are not responses")
    for name, text in spec.items():
        check_text(text, f"derived[{name!r}]")
    return dict(spec)


def compute_derived(formulas: dict, rows: list[dict], fs: FactorSet, responses: list) -> None:
    """Fill the derived columns of ``rows`` in place from their formulas (``doe.formula.evaluate``,
    dependency order; a missing input or a division by zero gives an empty cell). A column of the
    same name in the data is replaced: the formula is the definition (our choice). A formula
    that cannot be used (syntax, unknown or qualitative name, cycle) is an input error."""
    if not formulas:
        return
    from doe.formula import evaluate

    def value(row: dict, name: str):
        x = _num(row.get(name))   # a non-numeric input cell is an error, as for any response
        return x if math.isfinite(x) else None

    qualitative = [f.name for f in fs if f.kind == "categorical"]
    given = {name: [r.get(name) for r in rows] for name in formulas if name in rows[0]}
    problems = evaluate(formulas, rows, value, fs.names + list(responses), qualitative)
    if problems:
        name, e = next(iter(problems.items()))
        raise CLIError(f"derived[{name!r}]: {e}")
    for name, old in given.items():
        differ = sum(1 for o, r in zip(old, rows) if not _same(o, r[name]))
        if differ:   # a note, not an error: the formula is the definition
            print(f"note: derived[{name!r}] replaces the data column {name!r}; {differ} of {len(rows)} "
                  "values differ from the formula", file=sys.stderr)


def _same(cell, computed) -> bool:
    """A data cell equals a computed derived value (both empty, or the same number)."""
    try:
        x = _num(cell)
    except ValueError:
        return False
    if computed is None:
        return math.isnan(x)
    return x == computed or (math.isfinite(x) and abs(x - computed) <= 1e-12 * max(1.0, abs(computed)))


def response_exclusions(spec, responses: list, n_rows: int) -> dict:
    """The ``exclude`` key: ``{response: [data row numbers]}`` (1-based, as ``excluded_rows``):
    those runs are left out of that response's fit only (a per-response exclusion). Sorted
    and de-duplicated; an unknown response or a row outside the data is an input error."""
    spec = check_object(spec, "exclude")
    unknown = [k for k in spec if k not in responses]
    if unknown:
        raise CLIError(f"exclude: {unknown} are not responses")
    out = {}
    for name, items in spec.items():
        rows = {check_int(i, f"exclude[{name!r}]", 1, n_rows) for i in check_list(items, f"exclude[{name!r}]")}
        if rows:
            out[name] = sorted(rows)
    return out


def cmd_fit(args) -> dict:
    cfg = _read_json(args.config)
    fs = FactorSet.from_dicts(cfg["factors"])
    _responses(cfg)
    clash = [n for n in fs.names + list(cfg["responses"]) if n == "include"]
    if clash:
        raise CLIError("'include' is reserved for the include/exclude column; rename that factor or response")
    rows = _read_csv(args.data)
    if not rows:
        raise CLIError(f"{args.data}: no data rows")
    derived = derived_formulas(cfg.get("derived"), list(cfg["responses"]))
    for name in fs.names + list(cfg["responses"]):
        if name not in rows[0] and name not in derived:
            raise CLIError(f"{args.data}: missing column {name!r}")
    compute_derived(derived, rows, fs, list(cfg["responses"]))
    excluded_for = response_exclusions(cfg.get("exclude"), list(cfg["responses"]), len(rows))
    for resp, numbers in excluded_for.items():
        for i in numbers:
            rows[i - 1][resp] = None   # left out of this response's fit only (a missing value)
    excluded = []
    if "include" in rows[0]:
        keep = [include_flag(r["include"]) for r in rows]
        excluded = [i for i, k in enumerate(keep, 1) if not k]
        rows = [r for r, k in zip(rows, keep) if k]
        if not rows:
            raise CLIError(f"{args.data}: every row is excluded")
    coded = fs.to_coded([[r[n] if f.kind == "categorical" else _num(r[n]) for n, f in zip(fs.names, fs)]
                         for r in rows])
    terms = expand_model(cfg.get("model", "quadratic"), len(fs), fs.names, fs.qual)
    per_response = response_terms(cfg.get("models"), list(cfg["responses"]), fs, terms)
    method, cv, groups, n_comp, tol = _fit_settings(cfg)
    out = {"factors": fs.to_dicts(), "design_coded": coded, "method": method, "responses": {}}
    if excluded:
        out["excluded_rows"] = excluded  # 1-based data rows left out of the fit
    if excluded_for:
        out["excluded_for"] = excluded_for  # 1-based data rows left out of one response's fit
    for resp in cfg["responses"]:
        y = np.array([_num(r[resp]) for r in rows])
        rt = per_response[resp]
        if cfg.get("refine"):
            model, history = backward_eliminate(coded, y, rt, fs.names, resp, method, cv, groups,
                                                tol, n_comp, fs.qual)
        else:
            model = fit_response(coded, y, rt, fs.names, resp, method, n_comp, cv, groups, fs.qual)
            history = None
        d = model.to_dict()
        if history is not None:
            d["refinement"] = history
        out["responses"][resp] = d
    _write_json(args.out, out)
    return {r: {k: out["responses"][r]["summary"][k] for k in ("R2", "R2adj", "Q2", "model_validity",
                                                             "reproducibility")}
            for r in out["responses"]}


# --- optimize ---------------------------------------------------------------

def _natural_to_coded_map(fs: FactorSet, mapping: dict | None, key: str = "fixed") -> dict:
    out = {}
    for name, v in check_object(mapping, key).items():
        j = fs.index(name)
        if fs[j].kind != "categorical":
            v = check_number(v, f"{key}[{name!r}]")   # numeric text accepted (doe.limits)
        out[j] = float(np.atleast_1d(fs[j].to_coded(v))[0])
    return out


def cmd_optimize(args) -> dict:
    mdl = _read_json(args.model)
    cfg = _read_json(args.config)
    fs = FactorSet.from_dicts(mdl["factors"])
    responses = check_object(mdl["responses"], "model responses", optional=False)
    models = {name: ResponseModel.from_dict(d, fs.names, fs.qual) for name, d in responses.items()}
    goals_cfg = check_object(cfg.get("goals"), "goals")
    goals = [Goal.from_dict(name, g) for name, g in goals_cfg.items()]
    design = mdl.get("design_coded")
    if design is not None:
        rows = check_list(design, "design_coded")
        if not all(isinstance(r, list) and len(r) == len(fs) and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) for v in r) for r in rows):
            raise CLIError(f"design_coded: expected rows of {len(fs)} numbers")
    k = len(fs)
    lower = np.full(k, -1.0)
    upper = np.full(k, 1.0)
    for key in ("lower", "upper"):
        bad = [n for n in check_object(cfg.get(key), key) if fs[fs.index(n)].kind == "categorical"]
        if bad:
            raise CLIError(f"{key}: categorical factors {bad} have no bounds; use 'fixed' to hold a level")
    for j, v in _natural_to_coded_map(fs, cfg.get("lower"), "lower").items():
        lower[j] = v
    for j, v in _natural_to_coded_map(fs, cfg.get("upper"), "upper").items():
        upper[j] = v
    fixed = _natural_to_coded_map(fs, cfg.get("fixed"), "fixed")
    scheme = check_text(cfg.get("scheme", "distance"), "scheme")
    bounds = check_text(cfg.get("bounds", "clip"), "bounds")
    cons = validate(fs, cfg.get("constraints"))
    coded_cons = to_coded(fs, cons)
    res = optimize(models, goals, k, starts=np.asarray(mdl.get("design_coded")), lower=lower, upper=upper,
                   fixed=fixed, scheme=scheme, bounds=bounds,
                   categorical=fs.qual, constraints=coded_cons)
    nat = fs.to_natural(np.asarray(res["x_coded"]))[0]
    res["x_natural"] = dict(zip(fs.names, nat))
    for s in res["starts"]:
        s["x_natural"] = dict(zip(fs.names, fs.to_natural(np.asarray(s["x"]))[0]))
    if cons:
        res["constraints"] = [{**c, "value": lhs_value(c, res["x_natural"])} for c in cons]
    mc_cfg = cfg.get("monte_carlo")
    if mc_cfg is not None and mc_cfg is not False:
        mc_cfg = check_object(mc_cfg, "monte_carlo", optional=False)
    if mc_cfg:
        specs = {g.response: {"low": g.low, "high": g.high} for g in goals}
        res["monte_carlo"] = probability_of_failure(
            models, specs, fs, nat, mc_cfg.get("distributions"), mc_cfg.get("n", 10_000),
            mc_cfg.get("seed"), bool(mc_cfg.get("residual_noise", True)), coded_cons)
    _write_json(args.out, res)
    summary = {"x_natural": res["x_natural"], "predicted": res["predicted"], "desirability": res["desirability"]}
    if "monte_carlo" in res:
        summary["probability_of_failure"] = res["monte_carlo"]["probability_of_failure"]
    return summary


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m doe", description="Design of Experiments tool")
    sub = p.add_subparsers(dest="command", required=True)
    d = sub.add_parser("design", help="generate a design (CSV out)")
    d.add_argument("--config", required=True)
    d.add_argument("--out", required=True)
    d.add_argument("--info", help="optional JSON with design info and diagnostics")
    d.set_defaults(func=cmd_design)
    c = sub.add_parser("designs", help="compare candidate designs for an objective (JSON out)")
    c.add_argument("--config", required=True)
    c.add_argument("--out", required=True)
    c.set_defaults(func=cmd_designs)
    f = sub.add_parser("fit", help="fit response models (JSON out)")
    f.add_argument("--config", required=True)
    f.add_argument("--data", required=True)
    f.add_argument("--out", required=True)
    f.set_defaults(func=cmd_fit)
    o = sub.add_parser("optimize", help="optimise desirability, optional Monte Carlo (JSON out)")
    o.add_argument("--model", required=True)
    o.add_argument("--config", required=True)
    o.add_argument("--out", required=True)
    o.set_defaults(func=cmd_optimize)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = args.func(args)
    except (ValueError, KeyError, np.linalg.LinAlgError) as e:   # LimitError, CLIError, ... are ValueErrors
        msg = f"missing key {e}" if isinstance(e, KeyError) else str(e)
        print(f"error: {msg}", file=sys.stderr)
        return 2
    except Exception as e:   # last resort (module docstring): one line, exit 3, not an input error
        if os.environ.get("DOE_TRACEBACK"):
            raise
        print(f"error: internal error ({type(e).__name__}: {str(e)[:200]}); please report this input",
              file=sys.stderr)
        return 3
    print(json.dumps(_clean(summary), indent=2))
    return 0
