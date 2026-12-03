"""PDF report tables never break a number or a word (QA cycle 2, defect D9).

QTextDocument gave every column the same width and broke whatever did not fit: '0.72901 / 8',
'Tekrarl / anabili / rlik', a long response name letter by letter. ``report.column_widths``
gives each column at least its longest number or word and sets a wide table at 8 or 7 pt. The
check reads the text back from the written PDF: every number and every word of every table cell
must be there in one piece, as often as the tables hold it."""

import os
import re
from collections import Counter
from html import unescape

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")
pytest.importorskip("PySide6.QtPdf")

from doe_gui import engine, report  # noqa: E402
from doe_gui.grids import apply_response_items  # noqa: E402

LR = "Verim Oranı Çok Uzun Yanıt Adı İçin Bir Deneme ĞÜŞİÖÇ ğüşıöç"
LEVELS = ["Çinko İyodür", "Ağır Şeker Çözeltisi Uzun", "ıslak"]


@pytest.fixture(scope="module")
def stress(tmp_path_factory):
    from doe_gui.app import make_app

    make_app()
    p = engine.example_project()
    engine.simulate_example_responses(p)
    p.factors.append({"name": "Katalizör türü", "abbr": "Kat", "unit": "", "kind": "categorical",
                      "levels": LEVELS})
    for i, r in enumerate(p.worksheet):
        r["Katalizör türü"] = LEVELS[i % 3]
    items = [dict(r) for r in p.responses]
    old = items[0]["name"]
    items[0]["name"] = LR
    apply_response_items(p, items, {old: LR})
    p.goals[LR] = {"goal": "maximize", "low": 70, "target": 90, "weight": 1}
    fits = engine.fit_all(p)
    opt = engine.run_optimization(p, fits)
    html, images = report.build_report(p, fits, opt)
    pdf = tmp_path_factory.mktemp("rep") / "r.pdf"
    report.write_pdf(html, images, pdf)
    return html, pdf


def _pdf_text(pdf) -> str:
    from PySide6.QtPdf import QPdfDocument

    doc = QPdfDocument()
    doc.load(str(pdf))
    return "\n".join(doc.getAllText(i).text() for i in range(doc.pageCount()))


def _cells(html: str) -> list[str]:
    return [unescape(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", html, re.S)]


def test_no_number_or_word_is_broken(stress):
    html, pdf = stress
    text = _pdf_text(pdf)
    tokens = Counter(t for c in _cells(html) for t in c.split() if 3 <= len(t) <= report.WORD_CAP)
    assert tokens, "the report has tables"
    missing = {t: n for t, n in tokens.items() if text.count(t) < n}
    assert not missing, sorted(missing)[:20]


def test_numbers_get_their_full_width():
    rows = [[1, "N1", 0.729018, "Faktöriyel", "Ağır Şeker Çözeltisi Uzun", 123456.789]] * 3
    heads = ["Deney No", "Deney Adı", "Yanıt", "Tür", "Seviye", "Tekrarlanabilirlik"]
    pct, size = report.column_widths(heads, rows, 6)
    assert size in report.TABLE_SIZES and abs(sum(pct) - 100) < 0.5
    line = report.LINE_PT
    # longest number, cell word or bold header word of each column, in characters
    for j, need in enumerate([5 * report.BOLD, 5 * report.BOLD, 8, 10, 9, 18 * report.BOLD]):
        width_pt = pct[j] / 100 * line - report.cell_pad(size)
        assert width_pt >= int(need + 0.999) * report.CHAR_EM * size - 0.5, (heads[j], width_pt)


def test_small_table_keeps_its_own_layout():
    assert report.column_widths(["Konu", "Değer"], [["Proje", "Örnek"]]) is None
