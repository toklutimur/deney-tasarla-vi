"""Çalışma Tablosu (worksheet): Deney No, Deney Adı, Çalışma Sırası, Dahil/Hariç, then the
factors (blue headers) and the responses (green headers). Rows marked Hariç are grey and left out
of the fit. Excel/CSV import/export and clipboard.

Derived responses (a ``formula``, project format 5) are computed columns: tinted, headed
"= <name>", read-only (typing, pasting and Delete skip them) and recomputed by
``MainWindow.mark_dirty`` in the same undo step as the input edit. A value excluded from one
response's model only (``excluded_for``) is grey and struck through in that response's column;
"Yanıttan hariç tut / dahil et" (right-click menu, Ctrl+H) toggles it for the selected response
cells.

Model/view (QA3 D7): ``WorksheetModel`` reads the project's rows on demand, so only the visible
cells cost anything; an edit changes one row and repaints its cells instead of rebuilding the
table, and Dahil/Hariç is a delegate (a combo box painted in every row, a real one only while it
is being edited) instead of one QComboBox widget per row. The old QTableWidget took 63 s to open
2000 rows x 30 responses and 11 s per edit."""

from __future__ import annotations

import html
import math

from PySide6.QtCore import QAbstractTableModel, QItemSelection, QItemSelectionModel, QModelIndex, Qt, QTimer
from PySide6.QtGui import QAction, QBrush, QColor, QFont, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QPushButton, QStyle,
                               QStyledItemDelegate, QStyleOptionComboBox, QTableView)

from doe_gui import engine, tabular, texts, theme
from doe_gui.pages.base import NAME_COL_MAX, NAME_TIP_CHARS, BasePage, ColoredHeader, fmt, plain_label, plain_tip
from doe_gui.project import AmbiguousNumber, factor_levels, match_level, parse_number
from doe_gui.texts import run_type_label

# displayed run columns (Deney No = standard order, Deney Adı, Çalışma Sırası, Dahil/Hariç)
RUN_HEADS = {"std_order": "Deney No", "exp_name": "Deney Adı", "run_order": "Çalışma Sırası",
             "include": "Dahil/Hariç"}
READ_ONLY = ("std_order", "run_order")
INCLUDE = {True: "Dahil", False: "Hariç"}
HEAD_TIPS = {
    "std_order": "<p><b>Deney No</b>: tasarımdaki standart sıra.</p>",
    "exp_name": "<p><b>Deney Adı</b>: deneyin adı (N1, N2, ...); değiştirebilirsiniz.</p>",
    "run_order": "<p><b>Çalışma Sırası</b>: deneyleri bu (rastgele) sırayla yapın.</p>",
    "include": "<p><b>Dahil/Hariç</b>: <b>Hariç</b> seçilen deney gri görünür ve modele katılmaz "
               "(ör. hatalı bir ölçüm).</p>",
}
DERIVED_PREFIX = "= "    # header of a derived (formula) response column
SIZE_ROWS = 1000      # rows sampled for the column widths (QTableWidget's resizeContentsPrecision)
MIN_COL = 90          # px of a factor or response column


# Qt enum attributes cost ~4 us per lookup in PySide6 and data() runs for every painted cell and
# role: looked up once here (QA3 D7)
_DISPLAY, _EDIT, _TIP = Qt.DisplayRole, Qt.EditRole, Qt.ToolTipRole
_ALIGN_ROLE, _BG, _FG, _FONT = Qt.TextAlignmentRole, Qt.BackgroundRole, Qt.ForegroundRole, Qt.FontRole
_LEFT = int(Qt.AlignLeft | Qt.AlignVCenter)
_RIGHT = int(Qt.AlignRight | Qt.AlignVCenter)
_FLAGS_RO = Qt.ItemIsSelectable | Qt.ItemIsEnabled
_FLAGS_RW = _FLAGS_RO | Qt.ItemIsEditable
_VERTICAL = Qt.Vertical


def included(row: dict) -> bool:
    return row.get("include", True) is not False


class WorksheetModel(QAbstractTableModel):
    """The worksheet rows of ``page`` (sorted by standard order) as a table model. Every value
    is plain text (DisplayRole): names and level texts from a project or a file are never
    rendered as rich text."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.columns: list[str] = []
        self.heads: list[str] = []
        self.head_tips: list[str] = []
        self.rows: list[dict] = []
        self.derived: set[str] = set()
        self.formulas: dict[str, str] = {}     # derived response -> formula (read-only columns)
        self.responses: frozenset = frozenset()
        self._brushes = (QBrush(), QBrush())
        self._derived_brushes = (QBrush(), QBrush())
        self._strike = QFont()
        self._strike.setStrikeOut(True)

    def reset(self, columns, heads, head_tips, rows, derived, formulas=None, responses=()) -> None:
        self.beginResetModel()
        self.columns, self.heads, self.head_tips = columns, heads, head_tips
        self.rows, self.derived = rows, derived
        self.formulas, self.responses = dict(formulas or {}), frozenset(responses)
        t = theme.tokens()
        self._brushes = (QBrush(QColor(t["excluded"])), QBrush(QColor(t["excluded_fg"])))
        self._derived_brushes = (QBrush(QColor(t["derived"])), QBrush(QColor(t["derived_fg"])))
        self.endResetModel()

    def excluded_here(self, r: int, col: str) -> bool:
        """The value of row ``r`` is excluded from ``col``'s model only (``excluded_for``)."""
        names = self.rows[r].get("excluded_for")
        return bool(names) and col in names and col in self.responses

    # --- read ---
    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def text(self, r: int, c: int) -> str:
        col, v = self.columns[c], self.rows[r].get(self.columns[c])
        if col == "include":
            return INCLUDE[included(self.rows[r])]
        if isinstance(v, str):
            return v
        return fmt(v, 4 if col in self.derived else 10)

    def data(self, index, role=_DISPLAY):
        if role == _DISPLAY or role == _EDIT:
            return self.text(index.row(), index.column())
        if role == _ALIGN_ROLE:
            return _LEFT if self.columns[index.column()] in ("exp_name", "include") else _RIGHT
        if role == _BG or role == _FG:
            r, col = index.row(), self.columns[index.column()]
            if col == "include":
                return None
            if not included(self.rows[r]) or self.excluded_here(r, col):
                return self._brushes[0 if role == _BG else 1]
            if col in self.formulas:
                return self._derived_brushes[0 if role == _BG else 1]
            return None
        if role == _FONT:
            return self._strike if self.excluded_here(index.row(), self.columns[index.column()]) else None
        if role == _TIP:
            r, col = index.row(), self.columns[index.column()]
            if col == "std_order":
                return f"Tür: {run_type_label(str(self.rows[r].get('run_type', '')))}"
            if col == "include":
                return HEAD_TIPS["include"]
            tip = []
            if self.excluded_here(r, col):
                tip.append(f"Bu deney yalnızca '{col}' yanıtının modelinden hariç (diğer yanıtlar kullanır).")
            if col in self.formulas:
                tip.append(f"Formülle hesaplanır, düzenlenemez: {self.formulas[col]}")
            return plain_tip(" ".join(tip)) if tip else None
        return None

    def flags(self, index):
        col = self.columns[index.column()]
        return _FLAGS_RO if col in READ_ONLY or col in self.formulas else _FLAGS_RW

    def headerData(self, section, orientation, role=_DISPLAY):
        if orientation == _VERTICAL:
            return str(section + 1) if role == _DISPLAY else None
        if not 0 <= section < len(self.heads):
            return None
        if role == _DISPLAY:
            return self.heads[section]
        if role == _TIP:
            return self.head_tips[section] or None
        return None

    # --- write ---
    def setData(self, index, value, role=_EDIT) -> bool:
        if role != _EDIT or not index.isValid():
            return False
        if self.columns[index.column()] == "include" and isinstance(value, bool):
            self.page.set_included(index.row(), value)
        else:
            self.page.edit_cell(index.row(), index.column(), "" if value is None else str(value))
        return True

    def row_changed(self, r: int) -> None:
        self.dataChanged.emit(self.index(r, 0), self.index(r, len(self.columns) - 1))

    def all_changed(self) -> None:
        if self.rows and self.columns:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(self.columns) - 1))


class IncludeDelegate(QStyledItemDelegate):
    """Dahil/Hariç cells: painted as a combo box in every row (as the per-row QComboBox looked),
    edited with a real QComboBox that commits on choice."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.template = QComboBox(view)   # gives the stylesheet's QComboBox rules to the painting
        self.template.addItems(list(INCLUDE.values()))
        self.template.hide()

    def paint(self, painter, option, index) -> None:
        opt = QStyleOptionComboBox()
        self.template.ensurePolished()
        opt.initFrom(self.template)
        opt.rect = option.rect
        opt.currentText = index.data(Qt.DisplayRole) or ""
        opt.editable = False
        opt.frame = True
        opt.state = (opt.state | QStyle.State_Enabled) & ~QStyle.State_HasFocus & ~QStyle.State_MouseOver
        style = self.template.style()
        style.drawComplexControl(QStyle.CC_ComboBox, opt, painter, self.template)
        style.drawControl(QStyle.CE_ComboBoxLabel, opt, painter, self.template)

    def sizeHint(self, option, index):
        return self.template.sizeHint()

    def createEditor(self, parent, option, index):
        combo = QComboBox(parent)
        for key, label in INCLUDE.items():
            combo.addItem(label, key)
        combo.setToolTip(HEAD_TIPS["include"])
        combo.setProperty("loading", True)
        combo.currentIndexChanged.connect(lambda _=0, c=combo: self._chosen(c))
        return combo

    def _chosen(self, combo) -> None:
        if not combo.property("loading"):
            self.commitData.emit(combo)
            self.closeEditor.emit(combo, QStyledItemDelegate.NoHint)

    def setEditorData(self, editor, index) -> None:
        editor.setProperty("loading", True)
        editor.setCurrentIndex(max(0, editor.findData(index.data(Qt.DisplayRole) == INCLUDE[True])))
        editor.setProperty("loading", False)

    def setModelData(self, editor, model, index) -> None:
        model.setData(index, bool(editor.currentData()), Qt.EditRole)

    def updateEditorGeometry(self, editor, option, index) -> None:
        editor.setGeometry(option.rect)


class _Cell:
    """QTableWidgetItem-like view of one cell (text, setText, background, flags, toolTip): the
    tests and the screenshot script address cells this way."""

    def __init__(self, model: WorksheetModel, r: int, c: int):
        self.model, self.index = model, model.index(r, c)

    def text(self) -> str:
        return self.model.data(self.index) or ""

    def setText(self, text: str) -> None:
        self.model.setData(self.index, text, Qt.EditRole)

    def background(self) -> QBrush:
        return self.model.data(self.index, Qt.BackgroundRole) or QBrush()

    def foreground(self) -> QBrush:
        return self.model.data(self.index, Qt.ForegroundRole) or QBrush()

    def flags(self):
        return self.model.flags(self.index)

    def toolTip(self) -> str:
        return self.model.data(self.index, Qt.ToolTipRole) or ""


class _Head:
    def __init__(self, model: WorksheetModel, c: int):
        self.model, self.c = model, c

    def text(self) -> str:
        return self.model.headerData(self.c, Qt.Horizontal) or ""

    def toolTip(self) -> str:
        return self.model.headerData(self.c, Qt.Horizontal, Qt.ToolTipRole) or ""


class WorksheetTable(QTableView):
    """The worksheet view with Excel-style Ctrl+C / Ctrl+V / Delete, plus a few QTableWidget-like
    accessors (``item``, ``horizontalHeaderItem``, ``rowCount``, ``setCurrentCell``)."""

    def __init__(self, page):
        super().__init__()
        self.page = page

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Paste):
            self.page.paste()
            return
        if event.matches(QKeySequence.Copy):
            self.page.copy()
            return
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.state() != QTableView.EditingState:
            self.page.clear_selected()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        index = self.indexAt(event.position().toPoint())
        if event.button() == Qt.LeftButton and index.isValid() and self.page.is_include_column(index.column()):
            self.include_editor(index.row(), popup=True)   # one click opens the list, as the combo did

    def include_editor(self, row: int, popup: bool = False) -> QComboBox | None:
        """Open the Dahil/Hariç combo box of ``row`` (the editor the delegate creates)."""
        c = self.page.columns.index("include") if "include" in self.page.columns else -1
        if c < 0 or not 0 <= row < self.model().rowCount():
            return None
        index = self.model().index(row, c)
        self.setCurrentIndex(index)
        self.edit(index)
        editor = self.indexWidget(index) or next(
            (w for w in self.viewport().findChildren(QComboBox) if w.isVisible()), None)
        if popup and editor is not None:
            QTimer.singleShot(0, editor.showPopup)
        return editor

    # QTableWidget-like accessors
    def item(self, r: int, c: int) -> _Cell | None:
        m = self.model()
        return _Cell(m, r, c) if 0 <= r < m.rowCount() and 0 <= c < m.columnCount() else None

    def horizontalHeaderItem(self, c: int) -> _Head | None:
        return _Head(self.model(), c) if 0 <= c < self.model().columnCount() else None

    def rowCount(self) -> int:
        return self.model().rowCount()

    def columnCount(self) -> int:
        return self.model().columnCount()

    def setCurrentCell(self, r: int, c: int) -> None:
        self.setCurrentIndex(self.model().index(r, c))

    def currentRow(self) -> int:
        return self.currentIndex().row()

    def currentColumn(self) -> int:
        return self.currentIndex().column()

    def selected_cells(self) -> list[tuple[int, int]]:
        return [(i.row(), i.column()) for i in self.selectionModel().selectedIndexes()]


class WorksheetPage(BasePage):
    title = "Çalışma Tablosu"
    hint = ("Deneyleri Çalışma Sırası'na göre yapın ve ölçtüğünüz değerleri yeşil başlıklı yanıt sütunlarına "
            "girin. Excel'den hücre kopyalayıp Ctrl+V ile yapıştırabilirsiniz.")

    def __init__(self, main):
        super().__init__(main)
        bar = QHBoxLayout()
        for text, slot in (("İçe aktar (Excel/CSV)...", self.import_dialog),
                           ("Dışa aktar (Excel/CSV)...", self.export_dialog),
                           ("Kopyala", self.copy), ("Yapıştır", self.paste)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            bar.addWidget(b)
        self.simulate_btn = QPushButton("Örnek ölçümleri simüle et")
        self.simulate_btn.setToolTip("Yalnızca örnek projede: examples/make_responses.py ile yanıtları doldurur.")
        self.simulate_btn.clicked.connect(self.simulate)
        bar.addWidget(self.simulate_btn)
        bar.addStretch(1)
        self.body.addLayout(bar)
        self.design_warning = plain_label()
        self.design_warning.setObjectName("errorText")
        self.design_warning.setWordWrap(True)
        self.design_warning.setVisible(False)
        self.body.addWidget(self.design_warning)
        self.table = WorksheetTable(self)
        self.model = WorksheetModel(self)
        self.table.setModel(self.model)
        self.header = ColoredHeader(self.table)
        self.table.setHorizontalHeader(self.header)
        self.header.setSectionResizeMode(QHeaderView.Interactive)
        self.header.setResizeContentsPrecision(SIZE_ROWS)
        self.table.verticalHeader().setDefaultSectionSize(24)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)   # no per-row size hints
        self.include_delegate = IncludeDelegate(self.table)
        # right-click menu and Ctrl+H, not a toolbar button: the button row of a project without
        # per-response exclusions keeps its look (a sixth button wrapped it at 1024 px)
        self.exclude_action = QAction("Yanıttan hariç tut / dahil et", self.table)
        self.exclude_action.setShortcut(QKeySequence("Ctrl+H"))
        self.exclude_action.setShortcutContext(Qt.WidgetWithChildrenShortcut)
        self.exclude_action.setToolTip(texts.TIPS["exclude_for"])
        self.exclude_action.triggered.connect(self.toggle_excluded_for)
        self.table.addAction(self.exclude_action)
        self.table.setContextMenuPolicy(Qt.ActionsContextMenu)
        self.body.addWidget(self.table, 1)
        self.info = plain_label()
        self.info.setWordWrap(True)
        self.body.addWidget(self.info)
        self.columns: list[str] = []
        self.rows: list[dict] = []
        self._layout_key = None

    def on_show(self) -> None:
        # keyboard focus in the table, where the per-row combo boxes used to take it (not on a
        # toolbar button of the page)
        focus = QApplication.focusWidget()
        if focus is None or not self.isAncestorOf(focus):
            self.table.setFocus(Qt.OtherFocusReason)

    def is_include_column(self, c: int) -> bool:
        return 0 <= c < len(self.columns) and self.columns[c] == "include"

    def refresh(self) -> None:
        self._loading = True
        p = self.project
        self.simulate_btn.setVisible(p.example)
        factors, responses = p.factor_names, p.response_names
        columns = list(RUN_HEADS) + factors + responses
        self.rows = sorted(p.worksheet, key=lambda r: (r.get("std_order", 0), r.get("run_order", 0)))
        formulas = p.derived_formulas()
        heads = list(RUN_HEADS.values()) + [(DERIVED_PREFIX if n in formulas else "") + p.label(n)
                                            for n in factors + responses]
        tips = [HEAD_TIPS.get(c, "") for c in columns]
        for j, f in enumerate(p.factors, len(RUN_HEADS)):
            if f.get("kind") == "categorical":
                # deliberate rich text: level names come from the user or a file, escaped
                tips[j] = "<p>Nitel faktör. Seviyeler: " + html.escape(", ".join(factor_levels(f))) + "</p>"
        for j, name in enumerate(columns):
            if name in formulas and j >= len(RUN_HEADS) + len(factors):
                tips[j] = plain_tip(f"{heads[j]}: türetilmiş yanıt, formülle hesaplanır (salt okunur): "
                                    f"{formulas[name]}")
        for j in range(len(RUN_HEADS), len(columns)):
            if not tips[j] and len(heads[j]) > NAME_TIP_CHARS:
                tips[j] = plain_tip(heads[j])   # a long name is elided in the header (QA2 D7)
        # derived responses hold full-precision quotients: shown with 4
        # significant digits, stored unchanged (the cell text is only display)
        derived = {x["name"] for x in p.responses if x.get("derived")}
        old_include = self.columns.index("include") if "include" in self.columns else None
        kept = self._selection_state()
        self.columns = columns
        self.model.reset(columns, heads, tips, self.rows, derived, formulas, responses)
        self._restore_selection(kept)
        n_run = len(RUN_HEADS)
        self.header.set_roles({**{n_run + j: "factor_head" for j in range(len(factors))},
                               **{n_run + len(factors) + j: "response_head" for j in range(len(responses))}})
        if old_include is not None:
            self.table.setItemDelegateForColumn(old_include, None)
        self.table.setItemDelegateForColumn(columns.index("include"), self.include_delegate)
        key = (tuple(heads), len(self.rows) > 0)
        if key != self._layout_key:   # widths only when the columns change: an undo stays fast
            self._layout_key = key
            self._fit_columns()
        self._loading = False
        self._update_warning()
        self._update_info()

    def _selection_state(self) -> tuple:
        """(current row, column, selected ranges) before a model reset."""
        sm = self.table.selectionModel()
        cur = self.table.currentIndex()
        ranges = [(s.top(), s.left(), s.bottom(), s.right()) for s in sm.selection()] if sm is not None else []
        return (cur.row(), cur.column(), ranges) if cur.isValid() else (-1, -1, ranges)

    def _restore_selection(self, state: tuple) -> None:
        """Put the current cell and the selection back after a reset (an undo/redo, a refresh),
        clamped to the new table: the next typed value or Ctrl+V lands where the user was
        (QA4 D5: after Ctrl+Z there was no current cell and Ctrl+V went to row 1, Deney No)."""
        row, col, ranges = state
        n, m = self.model.rowCount(), self.model.columnCount()
        if not n or not m or row < 0:
            return
        sm = self.table.selectionModel()
        sm.setCurrentIndex(self.model.index(min(row, n - 1), min(col, m - 1)), QItemSelectionModel.NoUpdate)
        sel = QItemSelection()
        for top, left, bottom, right in ranges:
            if top < n and left < m:
                sel.select(self.model.index(top, left), self.model.index(min(bottom, n - 1), min(right, m - 1)))
        if sel.isEmpty():
            sel.select(sm.currentIndex(), sm.currentIndex())
        sm.select(sel, QItemSelectionModel.Select)

    def _fit_columns(self) -> None:
        self.table.resizeColumnsToContents()
        for j in range(len(RUN_HEADS), len(self.columns)):
            self.table.setColumnWidth(j, min(max(self.table.columnWidth(j), MIN_COL), NAME_COL_MAX))

    def _widen(self, c: int, text: str) -> None:
        """A typed value longer than its column widens it (up to the cap), as a rebuild did."""
        want = self.table.fontMetrics().horizontalAdvance(text) + 12
        if want > self.table.columnWidth(c):
            self.table.setColumnWidth(c, min(want, NAME_COL_MAX))

    def _update_warning(self) -> None:
        warning = engine.design_warning(self.project)
        self.design_warning.setText("⚠ " + warning if warning else "")
        self.design_warning.setVisible(bool(warning))

    def _update_info(self, extra: str = "") -> None:
        p = self.project
        if not p.worksheet:
            self.info.setText("Tablo boş: Yeni tasarım sihirbazıyla bir tasarım oluşturun veya bir Excel/CSV dosyası "
                              "içe aktarın.")
            return
        filled = ", ".join(f"{p.label(n)}: {p.filled_count(n)}/{len(p.worksheet)}" for n in p.response_names)
        excluded = len(p.worksheet) - len(p.included_rows())
        text = f"{len(p.worksheet)} deney" + (f" ({excluded} hariç)" if excluded else "") + "."
        per_response = sum(len(r.get("excluded_for") or ()) for r in p.worksheet)
        if per_response:
            text += f" Yalnızca bir yanıttan hariç değer: {per_response}."
        self.info.setText((extra + "  " if extra else "") + f"{text} Girilen ölçümler: {filled}")

    def _changed(self, rows=None, factor_touched: bool = False) -> None:
        """After an edit of the shown rows: repaint them (all when ``rows`` is None), update the
        counts and, when a factor column changed, the design warning. No rebuild."""
        if rows is None:
            self.model.all_changed()
        else:
            for r in rows:
                self.model.row_changed(r)
        if factor_touched:
            self._update_warning()
        self._update_info()

    def set_included(self, i: int, included_: bool) -> None:
        """Mark the displayed row ``i`` Dahil (True) or Hariç (False): one undo step."""
        if included(self.rows[i]) == included_:
            return
        self.main.record_undo("Dahil/Hariç")
        self.rows[i]["include"] = included_
        self.main.mark_dirty()
        self._changed([i])

    def _set_value(self, row: dict, col: str, text: str) -> str | None:
        """Store a typed value; returns a Turkish error text or None."""
        if col == "exp_name":
            row[col] = text.strip()
            return None
        if col == "include":
            from doe.cli import CLIError, include_flag

            try:
                row[col] = include_flag(text)
            except CLIError:
                return (f"Dahil/Hariç değeri anlaşılamadı ('{text.strip()[:60]}'); Dahil/Hariç, evet/hayır, "
                        "yes/no veya 1/0 yazın.")
            return None
        f = next((f for f in self.project.factors if f["name"] == col), None)
        if f is not None and f.get("kind") == "categorical":
            # the same level rule as import and the kind switch ('1,5' and '2.50' name '2.5')
            levels = [v.strip() for v in factor_levels(f)]
            level = match_level(levels, text)
            if text.strip() and level is None:
                return f"'{col}' için seviye şunlardan biri olmalı: {', '.join(levels)}."
            row[col] = level
            return None
        try:
            row[col] = parse_number(text)
        except AmbiguousNumber as e:
            return f"{e} ({col})"
        except ValueError:
            return f"'{text}' bir sayı değil ({col})."
        return None

    def edit_cell(self, r: int, c: int, text: str) -> None:
        """A typed cell (the model's setData): one undo step, the row repainted, no rebuild."""
        if self._loading or r >= len(self.rows) or c >= len(self.columns) or self.columns[c] in READ_ONLY:
            return
        if self.columns[c] in self.model.formulas:
            self.main.show_message("Formülle hesaplanan sütun", f"'{self.columns[c]}' türetilmiş bir yanıt: değerleri "
                                   "formülden hesaplanır ve elle girilemez. Formülü Yanıtlar penceresinde değiştirin.")
            return
        if text == self.model.text(r, c):
            # an editor committed without a change (Enter, click away): the shown text may be
            # rounded (4 significant digits for a derived response, 10 otherwise), so writing it
            # back would lose precision, clear the fits and add an undo step. QTableWidget skipped
            # unchanged text the same way (QA3 review C1). Our choice: the editor starts from the
            # shown text, as before; a real edit replaces the value.
            return
        col = self.columns[c]
        self.main.record_undo("hücre düzenleme")
        err = self._set_value(self.rows[r], col, text)
        self.main.mark_dirty()
        self._changed([r], factor_touched=col in self.project.factor_names)
        if not err:
            self._widen(c, self.model.text(r, c))
        else:
            self.main.show_message("Geçersiz değer", err)

    def paste(self) -> None:
        """Paste a tab-separated block with its top-left cell at the current cell: into the
        column the user selected (Deney Adı takes text, Dahil/Hariç takes Dahil/Hariç, yes/no,
        1/0). Deney No and Çalışma Sırası come from the design and are never overwritten: a paste
        that starts there is refused with the reason, cells of a wider block that land there are
        skipped and counted."""
        text = QGuiApplication.clipboard().text()
        if not text or not self.rows:
            return
        block = tabular.parse_clipboard(text)
        r0 = max(self.table.currentRow(), 0)
        c0 = max(self.table.currentColumn(), 0)
        if c0 < len(self.columns) and self.columns[c0] in READ_ONLY:
            self.main.show_message("Yapıştırma", f"'{RUN_HEADS[self.columns[c0]]}' sütunu tasarımdan gelir ve "
                                   "değiştirilemez. Yapıştırmak için Deney Adı, Dahil/Hariç, bir faktör veya bir "
                                   "yanıt sütununda bir hücre seçin.")
            return
        self.main.record_undo("yapıştırma")
        errors, outside, locked, computed = [], 0, 0, 0
        factors = set(self.project.factor_names)
        touched = False
        for i, line in enumerate(block):
            for j, val in enumerate(line):
                r, c = r0 + i, c0 + j
                if r >= len(self.rows) or c >= len(self.columns):
                    outside += 1
                    continue
                if self.columns[c] in READ_ONLY:
                    locked += 1
                    continue
                if self.columns[c] in self.model.formulas:
                    computed += 1
                    continue
                touched = touched or self.columns[c] in factors
                err = self._set_value(self.rows[r], self.columns[c], val)
                if err:
                    errors.append(f"Satır {r + 1}: {err}")
        self.main.mark_dirty()
        self._changed(range(r0, min(r0 + len(block), len(self.rows))), factor_touched=touched)
        notes = []
        if outside:
            notes.append(f"{outside} hücre tablonun dışında kaldığı için alınmadı.")
        if locked:
            notes.append(f"{locked} hücre Deney No / Çalışma Sırası sütununa denk geldiği için alınmadı "
                         "(bu sütunlar değiştirilemez).")
        if computed:
            notes.append(f"{computed} hücre formülle hesaplanan (türetilmiş) bir yanıt sütununa denk geldiği için "
                         "alınmadı.")
        if errors:
            self.main.show_message("Yapıştırma", "Bazı hücreler alınamadı:\n" + "\n".join(errors[:15] + notes))
        elif notes:
            self._update_info(" ".join(notes))

    def copy_text(self, r: int, c: int) -> str:
        """A cell as Ctrl+C copies it: numbers in full precision (the shortest text that reads
        back as the same float), not the rounded display text (QA4 D4: 4 significant digits
        of a derived response changed the values when pasted back). '.' is the decimal mark,
        as ``parse_number`` and Excel's clipboard import read it."""
        v = self.rows[r].get(self.columns[c])
        if isinstance(v, float) and math.isfinite(v):
            return str(int(v)) if v.is_integer() and abs(v) < 1e15 else repr(v)
        return self.model.text(r, c)

    def copy(self) -> None:
        cells = self.table.selected_cells()
        if not cells:
            return
        top, bottom = min(r for r, _ in cells), max(r for r, _ in cells)
        left, right = min(c for _, c in cells), max(c for _, c in cells)
        lines = ["\t".join(self.copy_text(r, c) for c in range(left, right + 1)) for r in range(top, bottom + 1)]
        QGuiApplication.clipboard().setText("\n".join(lines))

    def clear_selected(self) -> None:
        """Delete/Backspace: empty the selected factor, response and Deney Adı cells (one undo
        step; QA4 D12: Deney Adı was skipped silently). Cells that are empty already change
        nothing, so the fits, the saved state and the undo stack stay as they are (QA4 D11)."""
        cells = []
        for r, c in self.table.selected_cells():
            col = self.columns[c] if c < len(self.columns) else None
            if col is None or col in READ_ONLY + ("include",) or col in self.model.formulas or r >= len(self.rows):
                continue
            empty = "" if col == "exp_name" else None
            if self.rows[r].get(col) not in (None, ""):
                cells.append((r, col, empty))
        if not cells:
            return
        self.main.record_undo("hücreleri temizleme")
        touched = False
        for r, col, empty in cells:
            self.rows[r][col] = empty
            touched = touched or col in self.project.factor_names
        self.main.mark_dirty()
        self._changed(sorted({r for r, _, _ in cells}), factor_touched=touched)

    def selected_response_cells(self) -> list[tuple[int, str]]:
        """(displayed row, response) of every selected cell in a measured or derived response
        column."""
        out = []
        responses = set(self.project.response_names)
        for r, c in self.table.selected_cells():
            if r < len(self.rows) and c < len(self.columns) and self.columns[c] in responses:
                out.append((r, self.columns[c]))
        return sorted(set(out))

    def toggle_excluded_for(self) -> bool:
        """Exclude the selected response cells from their response's model only (the run stays in
        the other models), or include them again when every one of them is excluded already. One
        undo step; the rows are repainted, nothing is rebuilt."""
        cells = self.selected_response_cells()
        if not cells:
            self.main.show_message("Yanıttan hariç tut", "Önce bir yanıt sütununda (yeşil başlık) bir veya daha "
                                   "fazla hücre seçin. Deneyi tüm yanıtlardan çıkarmak için Dahil/Hariç sütununu "
                                   "kullanın.")
            return False
        exclude = not all(self.project.excluded_for(self.rows[r], name) for r, name in cells)
        self.main.record_undo("yanıttan hariç tutma" if exclude else "yanıta yeniden dahil etme")
        for r, name in cells:
            row = self.rows[r]
            names = [n for n in (row.get("excluded_for") or []) if n != name] + ([name] if exclude else [])
            if names:
                row["excluded_for"] = names   # a new list: undo snapshots never share it
            else:
                row.pop("excluded_for", None)
        self.main.mark_dirty()
        self._changed(sorted({r for r, _ in cells}))
        return True

    def import_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Tablo içe aktar", "", "Excel veya CSV (*.xlsx *.csv);;Tüm dosyalar (*)")
        if path:
            self.import_file(path)

    def import_file(self, path: str) -> None:
        p = self.project
        try:
            errs = p.validate_factors() + p.validate_responses()
            if errs:
                raise engine.EngineInputError("Önce faktör ve yanıt tanımlarını düzeltin:\n" + "\n".join(errs))
            if p.worksheet and not self.main.confirm("İçe aktarılan tablo mevcut çalışma tablosunun yerini alacak. "
                                                     "Devam edilsin mi?"):
                return
            table = tabular.read_table(path)
            self.main.record_undo("içe aktarma")
            notes: list[str] = []
            n = tabular.import_table(p, table, notes)
        except Exception as e:  # noqa: BLE001 - shown as a Turkish message
            self.main.show_error("İçe aktarma başarısız", e)
            return
        self.main.mark_dirty()
        self.main.refresh_all()
        self.main.status(f"{n} satır içe aktarıldı.")
        if notes:   # a column left out is said, never silent (QA4 D7)
            self.main.show_message("İçe aktarma notu", "\n".join(notes))

    def export_dialog(self) -> None:
        start = str(self.main.default_save_path(self.project.name, "tablo", ".xlsx"))
        path, flt = QFileDialog.getSaveFileName(self, "Tablo dışa aktar", start,
                                                "Excel (*.xlsx);;CSV (*.csv)")
        if path:
            self.export_file(path)

    def export_file(self, path: str) -> None:
        try:
            if path.lower().endswith(".csv"):
                tabular.export_csv(self.project, path)
            else:
                if not path.lower().endswith(".xlsx"):
                    path += ".xlsx"
                tabular.export_xlsx(self.project, path)
        except Exception as e:  # noqa: BLE001
            self.main.show_error("Dışa aktarma başarısız", e)
            return
        self.main.status(f"Tablo kaydedildi: {path}")

    def simulate(self) -> None:
        self.main.record_undo("örnek ölçüm simülasyonu")
        try:
            engine.simulate_example_responses(self.project)
        except Exception as e:  # noqa: BLE001
            self.main.show_error("Simülasyon başarısız", e)
            return
        self.main.mark_dirty()
        self.main.refresh_all()
