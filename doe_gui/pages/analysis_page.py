"""Analiz: fit settings, summary of fit, coefficient / observed-predicted /
residual plots, ANOVA and coefficient tables."""

from __future__ import annotations

import shiboken6
from PySide6.QtWidgets import (QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSpinBox, QSplitter,
                               QTableWidget, QTabWidget, QVBoxLayout, QWidget)
from PySide6.QtCore import Qt

from doe_gui import charts, engine, theme
from doe_gui.pages.base import (BasePage, FlowLayout, fill_table, fmt, labelled, name_combo, plain_label,
                                reason_label, set_header_tips, set_reason)
from doe_gui.project import MODELS, term_abbreviations
from doe_gui.texts import CV_LABELS, METHOD_LABELS, MODEL_LABELS, TIPS

ANOVA_ROWS = [("total_corrected", "Toplam (düzeltilmiş)"), ("regression", "Regresyon"), ("residual", "Artık"),
              ("lack_of_fit", "Uyum eksikliği"), ("pure_error", "Saf hata (tekrarlar)")]


SUMMARY_TIPS = {1: TIPS["r2"], 2: TIPS["r2adj"], 3: TIPS["q2"], 4: TIPS["validity"], 5: TIPS["reproducibility"],
                7: TIPS["n_terms"], 10: TIPS["condition"], 11: TIPS["method"]}


CHART_MIN_HEIGHT = charts.CHART_MIN_PX   # px of the chart row: below this the charts are unreadable
TAB_BAR = 40             # px of a tab bar above a chart pane


def fit_reason(p) -> str | None:
    """Why 'Modeli uydur' cannot work yet (None: it can)."""
    if not p.factors or p.validate_factors():
        return "Önce Faktörler sayfasında geçerli faktörler tanımlayın."
    if not p.worksheet:
        return "Çalışma tablosu boş: önce Tasarım sayfasında 'Oluştur'a basın."
    if not any(p.numeric_count(n) >= 2 for n in p.response_names):
        return "Çalışma Tablosu'nda en az bir yanıta en az 2 ölçüm girin."
    return None


def edit_reason(p) -> str | None:
    """Why 'Modeli düzenle' cannot open yet (None: it can)."""
    if not p.factors or p.validate_factors():
        return "Önce geçerli faktörler tanımlayın."
    if not p.responses:
        return "Önce en az bir yanıt tanımlayın."
    return None


def _table() -> QTableWidget:
    t = QTableWidget()
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    return t


class AnalysisPage(BasePage):
    title = "Analiz"
    hint = ("Her yanıt için regresyon modeli uydurulur. R2 uyumu, Q2 tahmin gücünü gösterir (ikisi de 1'e yakın "
            "ve aralarındaki fark 0,3'ten küçük olmalı). Model geçerliliği 0,25'in, tekrarlanabilirlik 0,5'in "
            "üzerinde olmalıdır.")

    def __init__(self, main):
        super().__init__(main)
        bar = FlowLayout()   # wraps at a narrow window (QA2 D6)
        self.model_combo = QComboBox()
        for m in MODELS:
            self.model_combo.addItem(MODEL_LABELS[m], m)
        self.method_combo = QComboBox()
        for k, v in METHOD_LABELS.items():
            self.method_combo.addItem(k.upper(), k)
            self.method_combo.setItemData(self.method_combo.count() - 1, v, Qt.ToolTipRole)
        self.refine_check = QCheckBox("Modeli incelt")
        self.cv_combo = QComboBox()
        for k, v in CV_LABELS.items():
            self.cv_combo.addItem(v, k)
        self.groups_spin = QSpinBox()
        self.groups_spin.setRange(2, 50)
        self.edit_btn = QPushButton("Modeli düzenle...")
        self.edit_btn.setObjectName("modelEditButton")
        self.edit_btn.clicked.connect(lambda: self.open_model_editor())
        self.model_editor = None
        self._drawn = None   # (fits, theme) the charts and tables show
        self.fit_btn = QPushButton("Modeli uydur")
        self.fit_btn.setObjectName("primary")
        self.fit_btn.clicked.connect(self.run_fit)
        for label, w, tip in (("Model:", self.model_combo, "model"), ("Yöntem:", self.method_combo, "method"),
                              ("", self.refine_check, "refine"), ("Çapraz doğrulama:", self.cv_combo, "cv"),
                              ("Grup:", self.groups_spin, "cv_groups")):
            lab = None
            if label:
                lab = QLabel(label)
                lab.setToolTip(TIPS[tip])
            w.setToolTip(TIPS[tip])
            bar.addWidget(labelled(lab, w))
        self.report_btn = QPushButton("Rapor oluştur...")
        self.report_btn.clicked.connect(lambda: self.main.export_report_dialog())
        buttons = QWidget()
        bl = QHBoxLayout(buttons)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.addWidget(self.report_btn)
        bl.addWidget(self.fit_btn)
        bar.add_right(buttons)
        self.body.addLayout(bar)
        self.fit_reason = reason_label()
        self.fit_reason.setAlignment(Qt.AlignRight)
        self.body.addWidget(self.fit_reason)
        self.own_models = plain_label()  # response names are project data
        self.own_models.setObjectName("pageHint")
        self.own_models.setWordWrap(True)
        self.body.addWidget(self.own_models)
        for w in (self.model_combo, self.method_combo, self.cv_combo):
            w.currentIndexChanged.connect(self._settings_changed)
        self.refine_check.toggled.connect(self._settings_changed)
        self.groups_spin.valueChanged.connect(self._settings_changed)

        resp_bar = QHBoxLayout()
        resp_bar.addWidget(QLabel("Gösterilen yanıt:"))
        self.resp_combo = name_combo(QComboBox())
        self.resp_combo.currentIndexChanged.connect(self._draw_response)
        resp_bar.addWidget(self.resp_combo)
        resp_bar.addWidget(self.edit_btn)
        self.status_label = plain_label()
        self.status_label.setWordWrap(True)
        resp_bar.addWidget(self.status_label, 1)
        self.body.addLayout(resp_bar)
        self.warn_label = plain_label()
        self.warn_label.setObjectName("errorText")
        self.warn_label.setWordWrap(True)
        self.warn_label.setVisible(False)
        self.body.addWidget(self.warn_label)

        split = QSplitter(Qt.Vertical)
        top = QWidget()
        tl = QHBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        top.setMinimumHeight(CHART_MIN_HEIGHT)   # a low window scrolls the page instead (QA2 D6)
        self.sof_canvas = charts.ChartCanvas(top, 5.5, 3.4)
        self.sof_canvas.setToolTip(TIPS["r2"] + TIPS["q2"] + TIPS["validity"] + TIPS["reproducibility"])
        self.coef_canvas = charts.ChartCanvas(top, 6.5, 3.4)
        tl.addWidget(self.sof_canvas, 1)
        tl.addWidget(self.coef_canvas, 1)
        split.addWidget(top)
        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(CHART_MIN_HEIGHT + TAB_BAR)   # never clips the charts (QA3 D6)
        split.setChildrenCollapsible(False)
        self.obs_canvas = charts.ChartCanvas(None, 6, 3)
        self.npp_canvas = charts.ChartCanvas(None, 6, 3)
        plots = QWidget()
        pl = QHBoxLayout(plots)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.addWidget(self.obs_canvas, 1)
        pl.addWidget(self.npp_canvas, 1)
        self.summary_table = _table()
        self.anova_table = _table()
        self.coef_table = _table()
        self.refine_table = _table()
        self.tabs.addTab(plots, "Gözlenen-tahmin ve artıklar")
        self.tabs.addTab(self.summary_table, "Özet tablosu")
        self.tabs.addTab(self.anova_table, "ANOVA")
        self.tabs.addTab(self.coef_table, "Katsayı tablosu")
        self.tabs.addTab(self.refine_table, "Model inceltme")
        split.addWidget(self.tabs)
        split.setSizes([360, 330])
        self.body.addWidget(split, 1)

    # --- settings -------------------------------------------------------------
    def refresh(self) -> None:
        self._loading = True
        s = self.project.fit
        self.model_combo.setCurrentIndex(max(0, self.model_combo.findData(s.get("model"))))
        self.method_combo.setCurrentIndex(max(0, self.method_combo.findData(s.get("method"))))
        self.refine_check.setChecked(bool(s.get("refine")))
        self.cv_combo.setCurrentIndex(max(0, self.cv_combo.findData(s.get("cv"))))
        self.groups_spin.setValue(int(s.get("cv_groups", 7)))
        self.groups_spin.setEnabled(s.get("cv") == "kfold")
        self._loading = False
        self.update_state()
        drawn = self._drawn
        if self.main.fits is None or drawn is None or drawn[0] is not self.main.fits or drawn[1] != theme.current():
            self.show_results()   # the same fits in the same theme are on screen already (QA4 D2)

    def update_state(self) -> None:
        set_reason(self.fit_btn, self.fit_reason, fit_reason(self.project),
                   "Her yanıt için regresyon modelini uydurur.")
        set_reason(self.edit_btn, None, edit_reason(self.project),
                   "Her yanıt için modelde kalacak terimleri seçin (elle model inceltme).")
        own = [n for n in self.project.response_names if (self.project.fit.get("models") or {}).get(n)]
        self.own_models.setText(("Kendi modeli olan yanıtlar: " + ", ".join(own)
                                 + ". Diğerleri 'Model:' ayarını kullanır.") if own else "")
        self.own_models.setVisible(bool(own))
        set_reason(self.report_btn, None, self.main.report_reason(),
                   "Projenin raporunu HTML veya PDF olarak kaydeder.")

    def open_model_editor(self, response: str | None = None):
        """'Modeli düzenle': the per-response term checklist. Modal when interactive; tests and
        screenshots get it shown non-modally and drive it."""
        from doe_gui.pages.model_editor import ModelEditor

        reason = edit_reason(self.project)
        if reason:
            self.main.show_message("Modeli düzenle", reason)
            return None
        if self.model_editor is not None and shiboken6.isValid(self.model_editor):
            self.model_editor.close()
            shiboken6.delete(self.model_editor)
        if response is None and self.resp_combo.currentText():
            response = self.resp_combo.currentText()
        self.model_editor = ModelEditor(self.main, response)
        if self.main.interactive:
            self.model_editor.exec()
        else:
            self.model_editor.show()
        return self.model_editor

    def _settings_changed(self, *_):
        if self._loading:
            return
        self.main.record_undo("model ayarı", "fit")
        self.project.fit.update(model=self.model_combo.currentData(), method=self.method_combo.currentData(),
                                refine=self.refine_check.isChecked(), cv=self.cv_combo.currentData(),
                                cv_groups=self.groups_spin.value())
        self.groups_spin.setEnabled(self.cv_combo.currentData() == "kfold")
        self.main.mark_dirty()
        self.show_results()

    # --- fit ------------------------------------------------------------------
    def run_fit(self) -> None:
        try:
            snapshot = type(self.project).from_dict(self.project.to_dict())
        except Exception as e:  # noqa: BLE001 - a project the checks refuse: Turkish message, no traceback
            self._failed(e)
            return
        self.main.run_job("Model uyduruluyor...", lambda: engine.fit_all(snapshot), self._fitted, self._failed)

    def _fitted(self, fits) -> None:
        self.main.set_fits(fits)
        skipped = [n for n in self.project.response_names if n not in fits]
        self.main.status("Model uyduruldu: " + ", ".join(fits)
                         + (f" (veri yok, atlandı: {', '.join(skipped)})" if skipped else ""))
        warnings = engine.model_warnings(self.project, fits)
        if warnings:
            self.main.show_message("Model uyarısı", "\n\n".join(warnings))

    def _failed(self, exc) -> None:
        self.main.show_error("Model uydurulamadı", exc)

    # --- display ------------------------------------------------------------
    def _show_warnings(self, fits) -> None:
        lines = engine.model_warnings(self.project, fits) if fits else []
        skipped = [n for n in self.project.response_names if fits and n not in fits]
        if skipped:
            lines.append("Veri olmadığı için modellenmedi (en az 2 ölçüm gerekir): " + ", ".join(skipped))
        self.warn_label.setText("\n".join("⚠ " + w for w in lines))
        self.warn_label.setVisible(bool(lines))

    def show_results(self) -> None:
        fits = self.main.fits
        self._drawn = (fits, theme.current())
        self._show_warnings(fits)
        current = self.resp_combo.currentText()
        self.resp_combo.blockSignals(True)
        self.resp_combo.clear()
        if fits:
            self.resp_combo.addItems(list(fits))
            if current in fits:
                self.resp_combo.setCurrentText(current)
        self.resp_combo.blockSignals(False)
        if not fits:
            msg = "Model henüz uydurulmadı: 'Modeli uydur' düğmesine basın."
            self.status_label.setText(msg)
            for c in (self.sof_canvas, self.coef_canvas, self.obs_canvas, self.npp_canvas):
                c.placeholder(msg)
            for t in (self.summary_table, self.anova_table, self.coef_table, self.refine_table):
                t.clear()
                t.setRowCount(0)
                t.setColumnCount(0)
            return
        self.status_label.setText("")
        self.sof_canvas.plot(charts.summary_of_fit, fits)
        rows = []
        for name, fr in fits.items():
            s = fr.model.summary
            rows.append([name, s["R2"], s["R2adj"], s["Q2"], s["model_validity"], s["reproducibility"], s["n"],
                         s["n_terms"], s["df_residual"], s["s_residual"], s["condition_number"],
                         fr.model.method.upper() + (f" ({fr.model.n_components} bileşen)" if fr.model.n_components else "")])
        fill_table(self.summary_table, ["Yanıt", "R2", "R2 düz.", "Q2", "Model geçerliliği", "Tekrarlanabilirlik",
                                        "N", "Terim", "Artık serb. d.", "Artık std. sapma", "Koşul sayısı", "Yöntem"], rows)
        set_header_tips(self.summary_table, SUMMARY_TIPS)
        self._draw_response()

    def _draw_response(self, *_):
        fits = self.main.fits
        name = self.resp_combo.currentText()
        if not fits or name not in fits:
            return
        fr = fits[name]
        label = self.project.label(name)
        self.coef_canvas.plot(charts.coefficient_plot, fr, label, term_abbreviations(self.project))
        self.obs_canvas.plot(charts.observed_vs_predicted, fr, label)
        self.npp_canvas.plot(charts.residual_normal_plot, fr, label)
        an = fr.model.anova
        rows = []
        for key, lab in ANOVA_ROWS:
            r = an.get(key, {})
            rows.append([lab, r.get("df"), r.get("SS"), r.get("MS"), r.get("F"), r.get("p")])
        fill_table(self.anova_table, ["Kaynak", "Serbestlik derecesi", "Kareler toplamı", "Kareler ortalaması",
                                      "F", "p"], rows)
        crow = engine.coefficient_rows(fr.model)
        fill_table(self.coef_table, ["Terim", "Katsayı", "Std. hata", "%95 GA alt", "%95 GA üst", "p"], crow)
        if fr.history:
            hrows = [[h["removed"] or "(tam model)", h["n_terms"], h["Q2"]] for h in fr.history]
        else:
            hrows = [["İnceltme kapalı", None, None]]
        fill_table(self.refine_table, ["Çıkarılan terim", "Kalan terim", "Q2"], hrows)
        self.status_label.setText(f"{label}: R2 = {fmt(fr.model.summary['R2'], 4)}, "
                                  f"Q2 = {fmt(fr.model.summary['Q2'], 4)}, N = {fr.model.summary['n']}")
