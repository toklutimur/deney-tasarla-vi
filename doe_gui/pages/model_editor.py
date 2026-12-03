"""'Modeli düzenle': a term checklist per response (the everyday hand reduction of a model).

The dialog edits a copy of ``project.fit["models"]``; nothing changes until Tamam, which records
one undo step "Modeli düzenle" and stores each response's term list (a list equal to the
"Model:" setting is stored as no entry). "Tümünü geri al" sets every response back to the
"Model:" setting. A term whose lower-order terms are not all selected (A*B without A) is
allowed (our choice), but listed as a hierarchy warning. Term names and response names come
from the project: they are shown as plain text (list items and ``plain_label``).

Terms are shown with the factors' abbreviations ('Sıc*Sür' for a long
'Sıcaklık ...*Süre ...'), so terms of long names stay distinguishable (QA2 D13); a factor
without an abbreviation, or one whose abbreviation another factor shares, is shown by name.
The list elides in the middle, and the tooltip holds the full term. The item's data role keeps
the real term string, which is what is stored.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout)

from doe_gui import engine
from doe_gui.grids import rename_term
from doe_gui.pages.base import plain_label, plain_tip
from doe_gui.project import term_abbreviations  # noqa: F401 - shared with the charts and the report
from doe_gui.texts import MODEL_EDITOR_HELP, MODEL_LABELS


class ModelEditor(QDialog):
    def __init__(self, main, response: str | None = None):
        super().__init__(main)
        self.main = main
        p = main.project
        self.setObjectName("modelEditor")
        self.setWindowTitle("Modeli düzenle")
        self.choices = engine.term_choices(p)
        self.short = term_abbreviations(p)
        self.default = engine.default_term_names(p)
        self.models: dict[str, list[str]] = {}
        for r in p.response_names:
            try:
                names = engine.model_term_names(p, r)
            except engine.EngineInputError:
                names = ["1"] + self.default  # a broken list (renamed factor): start from the default
            self.models[r] = [t for t in names if t != "1"]
            if "1" not in names:
                self.models[r].insert(0, "-1")
        self.current: str | None = None

        v = QVBoxLayout(self)
        help_label = QLabel(MODEL_EDITOR_HELP)  # static rich text
        help_label.setTextFormat(Qt.RichText)
        help_label.setWordWrap(True)
        v.addWidget(help_label)
        row = QHBoxLayout()
        left = QVBoxLayout()
        left.addWidget(QLabel("Yanıt:"))
        self.responses = QListWidget()
        self.responses.setObjectName("modelResponses")
        for r in p.response_names:
            self.responses.addItem(QListWidgetItem(r))  # item text is never rich text
        self.responses.currentRowChanged.connect(self._response_changed)
        self.responses.setMaximumWidth(260)
        left.addWidget(self.responses, 1)
        row.addLayout(left)
        right = QVBoxLayout()
        self.terms_title = plain_label("Terimler:")
        right.addWidget(self.terms_title)
        self.const_check = QCheckBox("Sabit terim (1)")
        self.const_check.setToolTip("Modelde sabit terim olsun mu? Neredeyse her zaman açık kalmalıdır.")
        self.const_check.toggled.connect(self._const_toggled)
        right.addWidget(self.const_check)
        self.terms = QListWidget()
        self.terms.setObjectName("modelTerms")
        self.terms.setTextElideMode(Qt.ElideMiddle)
        self.terms.itemChanged.connect(self._term_changed)
        right.addWidget(self.terms, 1)
        self.count_label = plain_label()
        right.addWidget(self.count_label)
        self.warn_label = plain_label()
        self.warn_label.setObjectName("errorText")
        self.warn_label.setWordWrap(True)
        right.addWidget(self.warn_label)
        row.addLayout(right, 1)
        v.addLayout(row, 1)

        buttons = QHBoxLayout()
        self.all_btn = QPushButton("Tümünü seç")
        self.all_btn.setToolTip("Bu yanıt için listedeki bütün terimleri seçer.")
        self.all_btn.clicked.connect(lambda: self._set_all(True))
        self.main_effects_btn = QPushButton("Yalnızca ana etkiler")
        self.main_effects_btn.setToolTip("Bu yanıt için yalnızca faktörlerin kendisini (doğrusal model) seçer.")
        self.main_effects_btn.clicked.connect(self._main_effects)
        self.reset_btn = QPushButton("Tümünü geri al")
        self.reset_btn.setToolTip("Bütün yanıtları 'Model:' ayarındaki modele döndürür "
                                  f"({MODEL_LABELS.get(p.fit.get('model'), p.fit.get('model'))}).")
        self.reset_btn.clicked.connect(self.reset_all)
        for b in (self.all_btn, self.main_effects_btn, self.reset_btn):
            buttons.addWidget(b)
        buttons.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Tamam")
        bb.button(QDialogButtonBox.Cancel).setText("İptal")
        bb.accepted.connect(self.apply)
        bb.rejected.connect(self.reject)
        buttons.addWidget(bb)
        v.addLayout(buttons)
        self.resize(760, 560)
        names = p.response_names
        self.responses.setCurrentRow(names.index(response) if response in names else 0)

    # --- per-response list -----------------------------------------------------------
    def _response_changed(self, row: int) -> None:
        names = self.main.project.response_names
        self.current = names[row] if 0 <= row < len(names) else None
        self._fill()

    def _fill(self) -> None:
        sel = self.models.get(self.current, [])
        self.terms.blockSignals(True)
        self.terms.clear()
        for t in self.choices:
            it = QListWidgetItem(self.term_label(t))
            it.setData(Qt.UserRole, t)
            it.setToolTip(plain_tip(t))
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            it.setCheckState(Qt.Checked if t in sel else Qt.Unchecked)
            self.terms.addItem(it)
        self.terms.blockSignals(False)
        self.const_check.blockSignals(True)
        self.const_check.setChecked("-1" not in sel)
        self.const_check.blockSignals(False)
        self.terms_title.setText(f"Terimler: {self.current}" if self.current else "Terimler:")
        self._update_info()

    def selected(self, response: str | None = None) -> list[str]:
        """Term strings of ``response`` (default: the shown one) as stored in fit.models."""
        return list(self.models.get(response or self.current, []))

    def term_label(self, term: str) -> str:
        """The shown text of ``term`` (abbreviations, module docstring)."""
        return rename_term(term, self.short) if self.short else term

    def set_term(self, term: str, on: bool) -> None:
        for i in range(self.terms.count()):
            it = self.terms.item(i)
            if it.data(Qt.UserRole) == term:
                it.setCheckState(Qt.Checked if on else Qt.Unchecked)
                return
        raise KeyError(term)

    def _term_changed(self, _it=None) -> None:
        if self.current is None:
            return
        chosen = [self.terms.item(i).data(Qt.UserRole) for i in range(self.terms.count())
                  if self.terms.item(i).checkState() == Qt.Checked]
        self.models[self.current] = ([] if self.const_check.isChecked() else ["-1"]) + chosen
        self._update_info()

    def _const_toggled(self, _on: bool) -> None:
        self._term_changed()

    def _set_all(self, on: bool) -> None:
        self.terms.blockSignals(True)
        for i in range(self.terms.count()):
            self.terms.item(i).setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.terms.blockSignals(False)
        self._term_changed()

    def _main_effects(self) -> None:
        mains = set(self.main.project.factor_names)
        self.terms.blockSignals(True)
        for i in range(self.terms.count()):
            it = self.terms.item(i)
            it.setCheckState(Qt.Checked if it.data(Qt.UserRole) in mains else Qt.Unchecked)
        self.terms.blockSignals(False)
        self._term_changed()

    def reset_all(self) -> None:
        for r in self.models:
            self.models[r] = list(self.default)
        self._fill()

    def _update_info(self) -> None:
        sel = [t for t in self.selected() if t != "-1"]
        n = len(sel) + (0 if "-1" in self.selected() else 1)
        runs = len(self.main.project.included_rows())
        self.count_label.setText(f"Seçili terim: {n} (sabit dahil) · dahil edilen deney: {runs}")
        problems = engine.hierarchy_missing(self.main.project, sel) if self.current else []
        lines = []
        if problems:
            shown = ", ".join(f"{t} için {m}" for t, m in problems[:6]) + (" ..." if len(problems) > 6 else "")
            lines.append(f"⚠ Hiyerarşi bozuk: {shown} modelde yok. Genellikle alt terimler de seçilmelidir.")
        if not sel and "-1" not in self.selected():
            lines.append("⚠ Yalnızca sabit terim seçili: model ortalamayı tahmin eder.")
        if n >= runs > 0:
            lines.append(f"⚠ Terim sayısı ({n}) dahil deney sayısından ({runs}) küçük olmalı.")
        self.warn_label.setText("\n".join(lines))
        self.warn_label.setVisible(bool(lines))

    # --- apply ---------------------------------------------------------------------
    def changes(self) -> dict[str, list[str]]:
        """The ``fit.models`` the dialog would store: only responses that differ from the
        'Model:' setting get an entry."""
        return {r: list(terms) for r, terms in self.models.items() if sorted(terms) != sorted(self.default)}

    def apply(self) -> None:
        p = self.main.project
        new = self.changes()
        if new != (p.fit.get("models") or {}):
            self.main.record_undo("Modeli düzenle")
            p.fit["models"] = new
            self.main.mark_dirty()
            self.main.refresh_all()
            self.main.status("Model terimleri değişti: 'Modeli uydur' ile yeniden uydurun.")
        self.accept()

