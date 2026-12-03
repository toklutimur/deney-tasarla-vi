"""Worksheet import/export (CSV, Excel .xlsx) and clipboard text parsing.

Exported files use the CLI's column layout (``run_order, std_order, run_type,
exp_name, include, <factors>, <responses>``; ``include`` is written 1/0), so an
exported CSV can be fed straight into ``python -m doe fit --data`` and the rows
marked 'Hariç' stay out of the CLI fit too. CSV is written UTF-8 with BOM so Excel shows
Turkish characters correctly; import accepts comma, semicolon or tab separators
(Turkish Excel writes ';', detected from the header line or Excel's ``sep=`` line), comma
decimals, and UTF-8, UTF-16 (with BOM), Windows-1254 or Windows-1252 text (``decode_csv``).
Every read failure is a Turkish message.

Text columns round-trip exactly: qualitative levels and ``exp_name`` are written as text and
read back as text, so '01', '1,5', '1.50' and '1e3' stay what they were (only factor and response
columns that hold numbers are parsed as numbers). A qualitative cell is mapped to one of the
factor's defined levels: same text first, else the one level with the same number (an Excel
cell holding 1 for the level '01'); anything else is rejected at import with the row and the
value. An empty factor cell (quantitative or qualitative) is rejected with a Turkish message
naming the row, and so is a ``std_order``/``run_order`` cell that is not a whole number >= 1 (``_order``).
"""

from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from doe_gui.project import (HEADER_ALIASES, RESERVED, RUN_COLUMNS, Project, ProjectError, factor_levels,  # noqa: F401
                              header_key, match_level, parse_number, write_atomic)

# Text cells starting with one of these are run as formulas by Excel/LibreOffice
# ("=HYPERLINK(...)", "@SUM(...)", "+cmd|..."): CSV/formula injection (OWASP).
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


# A trigger after leading whitespace, or after a separator inside the cell: a spreadsheet that
# splits on a different delimiter (Turkish Excel splits on ';') would start a new cell there.
_LEADING = re.compile(r"\s*[=+\-@]")
# CR and LF count as separators too: a lax parser may start a new record there
_INNER = re.compile(r"([,;\t\r\n]\s*)([=+\-@])")
_INNER_GUARDED = re.compile(r"([,;\t\r\n]\s*)'([=+\-@])")


def _dangerous(v) -> bool:
    return isinstance(v, str) and (v.startswith(FORMULA_START) or bool(_LEADING.match(v))
                                   or bool(_INNER.search(v)))


def _guard(s: str) -> str:
    """Neutralise a text cell for CSV: an apostrophe before every trigger that follows a
    separator inside the text (the cell a ';'-splitting Excel would start there begins with
    "'", i.e. text), and one in front of a cell that starts with a trigger (after spaces)."""
    s = _INNER.sub(r"\1'\2", s)
    return "'" + s if s.startswith(FORMULA_START) or _LEADING.match(s) else s


def _unguard(s: str) -> str:
    """Undo ``_guard`` (import). Known limit: a genuine "';'=" inside a text loses its
    apostrophe on a CSV round trip."""
    if s.startswith("'") and (s[1:].startswith(FORMULA_START) or _LEADING.match(s[1:])):
        s = s[1:]
    return _INNER_GUARDED.sub(r"\1\2", s)


def export_rows(project: Project) -> tuple[list[str], list[list]]:
    cols = project.worksheet_columns()
    return cols, [[(1 if r.get(c, True) is not False else 0) if c == "include" else r.get(c) for c in cols]
                  for r in project.worksheet]


def _csv_value(v):
    """Numbers stay numbers (written unquoted: -1.5 is not neutralised); every text field is
    quoted, and text a spreadsheet could execute gets a leading apostrophe, which Excel hides
    and ``import_table`` strips again."""
    if v is None:
        return ""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    # data cells never need line breaks; a CR/LF inside a field ends a record in lax parsers
    return _guard(re.sub(r"[\r\n]", " ", str(v)))


def export_csv(project: Project, path: str | Path) -> None:
    """Comma-separated, UTF-8 with BOM. Our choice: ',' (not the ';' Turkish Excel expects)
    because ``python -m doe fit --data`` reads comma CSV; every text field is quoted
    (QUOTE_NONNUMERIC), so Excel with either separator keeps a text cell in one piece, and
    triggers after a separator inside the cell are neutralised as well (``_dangerous``)."""
    cols, rows = export_rows(project)

    def write(tmp):
        with open(tmp, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh, quoting=csv.QUOTE_NONNUMERIC)
            w.writerow([_csv_value(c) for c in cols])
            for r in rows:
                w.writerow([_csv_value(v) for v in r])

    write_atomic(path, write)   # a failed export leaves the old file and no .tmp (QA3 D3)


def export_xlsx(project: Project, path: str | Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    cols, rows = export_rows(project)
    wb = Workbook()
    ws = wb.active
    ws.title = "Çalışma Tablosu"
    for i, line in enumerate([cols] + rows, 1):
        for j, v in enumerate(line, 1):
            cell = ws.cell(row=i, column=j, value=v)
            if _dangerous(v):
                # openpyxl stores any '='-text as a formula: force a plain string, and set
                # Excel's quote prefix so editing the cell does not turn it into one either
                cell.data_type = "s"
                cell.quotePrefix = True
            if i == 1:
                cell.font = Font(bold=True)
    write_atomic(path, wb.save)


def decode_csv(raw: bytes) -> str:
    """Text of a CSV file. UTF-16 with a BOM (Excel's 'Unicode text'), UTF-8 (a BOM is dropped),
    then Windows-1254 (Turkish Excel), then Windows-1252. Raises a
    Turkish ProjectError when none fits (our choice: no latin-1 fallback that would turn a
    binary file into garbage silently)."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    else:
        for enc in ("utf-8-sig", "cp1254", "cp1252"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
    raise ProjectError("CSV dosyasının karakter kodlaması tanınamadı (UTF-8, Windows-1254 veya Windows-1252 "
                       "olmalı). Dosyayı Excel'de 'CSV UTF-8' olarak kaydedip yeniden deneyin.")


DELIMITERS = (",", ";", "\t")


def csv_delimiter(first_line: str, second_line: str = "") -> str:
    """The delimiter that splits the header line into the most fields (quotes respected; a
    quoted 'Sıcaklık, °C' does not count). On a tie, the one that splits the first data line
    into as many fields as the header ('Sıcaklık, °C;Süre' over '20,5;3,5' is ';'), then ','
    (the CLI's), ';', tab."""
    def n(line, d):
        return len(next(csv.reader([line], delimiter=d), []))

    return max(DELIMITERS, key=lambda d: (n(first_line, d), bool(second_line) and n(second_line, d) == n(first_line, d),
                                          -DELIMITERS.index(d)))


def _read_csv(path: Path) -> list[list[str]]:
    text = decode_csv(path.read_bytes())
    text = text.removeprefix("﻿")   # a BOM inside UTF-16 text
    lines = text.splitlines()[:2] if text.strip() else [","]
    # Excel's 'sep=;' line names the delimiter and is not data
    m = re.fullmatch(r"\s*sep=(.)\s*", lines[0])
    if m:
        delim = m.group(1)
        text = text.split("\n", 1)[1] if "\n" in text else ""
    else:
        delim = csv_delimiter(lines[0], lines[1] if len(lines) > 1 else "")
    # StringIO, not splitlines(): a quoted cell may contain a line break or a CR
    return [row for row in csv.reader(io.StringIO(text, newline=""), delimiter=delim) if any(c.strip() for c in row)]


def _read_xlsx(path: Path) -> list[list]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    wb.close()
    return [r for r in rows if any(v not in (None, "") for v in r)]


def _bad_excel(path: Path) -> ProjectError:
    return ProjectError(f"Excel dosyası açılamadı: {path.name}. Dosya bozuk ya da gerçek bir Excel (.xlsx) dosyası "
                        "değil (örneğin uzantısı değiştirilmiş bir CSV). Excel'de açıp .xlsx olarak yeniden "
                        "kaydedin veya CSV olarak içe aktarın.")


def read_table(path: str | Path) -> list[list]:
    """Rows of a .xlsx/.xlsm or CSV file; every failure is a Turkish ProjectError (never the
    library's English text)."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".xls":
        raise ProjectError(f"Eski Excel biçimi (.xls) desteklenmiyor: {path.name}. Dosyayı Excel'de .xlsx veya "
                           "CSV olarak kaydedip yeniden deneyin.")
    try:
        if suffix in (".xlsx", ".xlsm"):
            try:
                return _read_xlsx(path)
            except (FileNotFoundError, PermissionError):
                raise
            except Exception:  # noqa: BLE001 - zip/XML errors of a damaged file (BadZipFile, KeyError, ...)
                raise _bad_excel(path) from None
        return _read_csv(path)
    except ProjectError:
        raise
    except FileNotFoundError:
        raise ProjectError(f"Dosya bulunamadı: {path}") from None
    except PermissionError:
        raise ProjectError(f"Dosya okunamadı: {path.name}. Erişim izni yok veya dosya başka bir programda "
                           "(örneğin Excel'de) açık.") from None
    except (UnicodeDecodeError, OSError, ValueError, KeyError, csv.Error):
        raise ProjectError(f"Dosya okunamadı: {path.name}. Dosya bozuk veya desteklenmeyen bir biçimde.") from None


def _cell(v):
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip()
    s = _unguard(s).strip()  # apostrophes added by export_csv against formula injection
    if not s:
        return None
    try:
        return parse_number(s)
    except ValueError:
        return s


def _text_cell(v) -> str | None:
    """A cell read as text (qualitative levels, ``exp_name``): CSV gives the text as written,
    XLSX may give a number when the user typed one (1 -> '1', 1.5 -> '1.5')."""
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return _level_text(float(v))
    s = _unguard(str(v).strip()).strip()
    return s or None


def _level(f: dict, raw, text: str, n: int) -> str:
    """The defined level of qualitative factor ``f`` that the cell means (module docstring)."""
    levels = [lv.strip() for lv in factor_levels(f)]
    level = match_level(levels, raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) else text)
    if level is not None:
        return level
    shown = ", ".join(levels[:20]) + (", ..." if len(levels) > 20 else "")
    raise ProjectError(f"Satır {n}: '{f['name']}' değeri ({text[:60]!r}) bu nitel faktörün seviyelerinden biri "
                       f"değil: {shown}.\nDeğeri düzeltin veya Faktörler penceresinde seviyeyi ekleyin.")


def import_table(project: Project, table: list[list], notes: list | None = None) -> int:
    """Merge a table (header + rows) into the worksheet; returns the row count.

    Columns are matched by name (factor/response names, the CLI run columns or
    their Turkish headers, ``project.header_key``). Every factor column must be present. The
    worksheet is replaced by the imported rows (our choice: import means "this is my data").
    No column is dropped silently (QA4 D7): a header that appears twice is refused, and a
    column with data that matches nothing, or a response the table lacks, is listed in
    ``notes`` (Turkish) for the user.
    """
    if len(table) < 2:
        raise ProjectError("Tabloda başlık satırı ve en az bir veri satırı olmalı.")
    header = [str(h).strip() if h is not None else "" for h in table[0]]
    header = [_unguard(h) for h in header]
    known = set(project.factor_names + project.response_names)
    norm, unused = {}, []
    for i, h in enumerate(header):
        key = h if h in known else (header_key(h) or h)
        # 'Temperature (°C)' -> 'Temperature'
        if key not in known and " (" in key:
            key = key.split(" (")[0]
        if key not in known and key not in RESERVED:
            if any(i < len(r) and r[i] is not None and str(r[i]).strip() for r in table[1:]):
                unused.append(h or f"{i + 1}. sütun (başlıksız)")
            continue
        if key in norm:
            raise ProjectError(f"İçe aktarılan tabloda '{header[norm[key]]}' ve '{h}' sütunları aynı sütunu "
                               f"({key}) gösteriyor. Birini silin veya yeniden adlandırın.")
        norm[key] = i
    missing = [n for n in project.factor_names if n not in norm]
    if missing:
        raise ProjectError("İçe aktarılan tabloda şu faktör sütunları yok: " + ", ".join(missing)
                           + ".\nSütun başlıkları faktör adlarıyla aynı olmalı.")
    if notes is not None:
        if unused:
            notes.append("Şu sütunlar hiçbir faktör veya yanıtla eşleşmedi ve alınmadı: "
                         + ", ".join(unused[:20]) + ".")
        absent = [n for n in project.response_names if n not in norm]
        if absent:
            notes.append("Tabloda şu yanıt sütunları yok; boş bırakıldı: " + ", ".join(absent[:20]) + ".")
    rows = []
    for n, raw in enumerate(table[1:], 1):
        raw = list(raw) + [None] * (len(header) - len(raw))
        row = {"run_order": n, "std_order": n, "run_type": "imported"}
        for c in RUN_COLUMNS:
            if c in norm:
                if c == "run_type":
                    t = _text_cell(raw[norm[c]])
                    if t is not None:
                        row[c] = t
                    continue
                row[c] = _order(raw[norm[c]], c, n, row[c])
        name = _text_cell(raw[norm["exp_name"]]) if "exp_name" in norm else None
        row["exp_name"] = f"N{row['std_order']}" if name is None else name
        row["include"] = _include(raw[norm["include"]], n) if "include" in norm else True
        for f in project.factors:
            cell = raw[norm[f["name"]]]
            if f.get("kind") == "categorical":
                text = _text_cell(cell)
                if text is None:
                    levels = [lv.strip() for lv in factor_levels(f)]
                    shown = ", ".join(levels[:20]) + (", ..." if len(levels) > 20 else "")
                    raise ProjectError(f"Satır {n}: '{f['name']}' nitel faktörünün hücresi boş. Her deney için "
                                       f"seviyelerden birini girin: {shown}.")
                v = _level(f, cell, text, n)
            else:
                v = _cell(cell)
                if v is None:
                    raise ProjectError(f"Satır {n}: '{f['name']}' faktörünün hücresi boş. Her deney için faktörün "
                                       "ayarını sayı olarak girin.")
                if not isinstance(v, float):
                    raise ProjectError(f"Satır {n}: '{f['name']}' değeri sayı değil ({str(cell)[:60]!r}).")
            row[f["name"]] = v
        for r in project.responses:
            v = _cell(raw[norm[r["name"]]]) if r["name"] in norm else None
            if v is not None and not isinstance(v, float):
                raise ProjectError(f"Satır {n}: '{r['name']}' değeri sayı değil ({v!r}).")
            row[r["name"]] = v
        rows.append(row)
    project.worksheet = rows
    return len(rows)


ORDER_HEADS = {"std_order": "Deney No", "run_order": "Çalışma Sırası"}
MAX_ORDER = 10 ** 9


def _order(cell, col: str, n: int, default: int) -> int:
    """A ``std_order``/``run_order`` cell: a whole number from 1 to 10^9 (an empty cell keeps the
    row number). Anything else is rejected with the row: text there broke 'Modeli uydur' and a
    project saved with it did not open again (QA2 D1)."""
    v = _cell(cell)
    if v is None:
        return default
    if not isinstance(v, float) or not v.is_integer() or not 1 <= v <= MAX_ORDER:
        raise ProjectError(f"Satır {n}: '{ORDER_HEADS[col]}' ({col}) değeri 1 veya daha büyük bir tam sayı olmalı "
                           f"(bulunan: {str(cell).strip()[:60]!r}).\nSütunu düzeltin veya silin; boş bırakılırsa satır "
                           "numarası kullanılır.")
    return int(v)


def _include(v, n: int) -> bool:
    from doe.cli import CLIError, include_flag

    v = _cell(v)
    try:
        return include_flag(v)
    except CLIError:
        raise ProjectError(f"Satır {n}: Dahil/Hariç değeri anlaşılamadı ({v!r}); 1/0, Dahil/Hariç veya "
                           "Incl/Excl yazın.") from None


def _level_text(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else repr(v)


def parse_clipboard(text: str) -> list[list[str]]:
    """Excel copies cells as tab-separated lines."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    return [line.split("\t") for line in lines]
