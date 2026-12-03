"""Optimizasyon: goals, factor limits, Monte Carlo settings, best settings,
probability of failure, a contour plot at the optimum and a sweet-spot map."""

from __future__ import annotations

import html

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (QBoxLayout, QCheckBox, QComboBox, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView,
                               QLabel, QPushButton, QScrollArea, QSpinBox, QSplitter, QTableWidget, QTabWidget,
                               QVBoxLayout, QWidget)

from doe import progress
from doe.limits import MAX_MC_N
from doe_gui import charts, engine, theme
from doe_gui.pages.analysis_page import fit_reason
from doe_gui.pages.base import (BasePage, cap_columns, cell_combo, fill_table, fmt, item, name_combo, name_item,
                                keep_wrapped_height, plain_label, reason_label, set_header_tips, set_reason)
from doe_gui.project import DISTRIBUTIONS, GOALS, factor_levels, parse_number
from doe_gui.texts import DIST_LABELS, GOAL_LABELS, TIPS

GOAL_COLS = ["Yanıt", "Amaç", "Alt sınır", "Hedef", "Üst sınır", "Ağırlık", "Kritik"]
FACTOR_COLS = ["Faktör", "Alt sınır", "Üst sınır", "Sabit", "MC dağılımı", "Parametre"]
GOAL_TIPS = {1: TIPS["goal"], 2: TIPS["low"], 3: TIPS["target"], 4: TIPS["high"], 5: TIPS["weight"],
             6: TIPS["critical"]}
FACTOR_TIPS = {1: TIPS["limit_low"], 2: TIPS["limit_high"], 3: TIPS["fixed"], 4: TIPS["mc_dist"],
               5: TIPS["mc_param"]}
HELD_COLS = ["Sabit tutulan faktör", "Değer (boş = optimum)"]
QUAL_DIST_REASON = ("Nitel bir faktörün Monte Carlo dağılımı her zaman 'Sabit': seviyeler arasında sapma "
                    "tanımlı değildir. Sapmayı nicel faktörlere girin.")


def _compact(t: QTableWidget) -> QTableWidget:
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
    t.horizontalHeader().setStretchLastSection(True)
    return t


LEFT_MIN, RIGHT_MIN = 330, 380   # px of the two panes: neither is squeezed to a strip (QA2 D7)
RESULT_NAME_MAX = 170            # px of a name column in the small result tables
PLOT_CANVAS_MIN = 400            # px of the contour / sweet-spot canvas: the axes keep >= 250 px under
                                 # the title and the legend below (QA3 D6: 73 px at 1400x900)
HELD_MAX = 96                    # px of the held-factor table under the sweet spot
PLOT_MIN_HEIGHT = PLOT_CANVAS_MIN + HELD_MAX + 70   # px of the plot tabs (tab bar, table, note): a lower
                                 # window scrolls the page instead of laying the table over the chart
RESULT_MIN_HEIGHT = 96           # px of a result table: header and two rows
STACK_BELOW = 420                # px of the Sonuç box below which the two result tables stack


class _FixedTabs(QTabWidget):
    """The plot tabs take the height left over, at least ``PLOT_MIN_HEIGHT``. Without this the
    wrapped note under the chart made the tab widget height-for-width, the right pane asked for
    its preferred ~940 px and squeezed the Sonuç box under the axis choosers."""

    def hasHeightForWidth(self) -> bool:
        return False


def _round(v: float) -> float:
    return float(f"{v:.4g}")


def default_limits(values: list[float], goal: str) -> dict:
    """Suggested limits for a newly chosen goal, from the measured values (a novice does not
    know what 'low' and 'target' should be): maximize -> low = smallest, target = largest
    measurement; minimize -> target = smallest, high = largest; target -> low/high = range,
    target = middle. Empty when there are fewer than two distinct values."""
    if len(values) < 2 or goal not in ("maximize", "minimize", "target"):
        return {}
    lo, hi = min(values), max(values)
    if not hi > lo:
        return {}
    r_lo, r_hi = _round(lo), _round(hi)
    if not r_hi > r_lo:
        r_lo, r_hi = lo, hi
    if goal == "maximize":
        return {"low": r_lo, "target": r_hi}
    if goal == "minimize":
        return {"target": r_lo, "high": r_hi}
    mid = _round((lo + hi) / 2)
    if not r_lo < mid < r_hi:
        mid = (r_lo + r_hi) / 2
    return {"low": r_lo, "target": mid, "high": r_hi}


def optimize_reason(p) -> str | None:
    reason = fit_reason(p)
    if reason:
        return reason
    if not any((p.goals.get(n) or {}).get("goal", "none") != "none" for n in p.response_names):
        return "Hedefler tablosunun 'Amaç' sütununda en az bir yanıt için Maksimize, Minimize veya Hedef seçin."
    return None


RESULT_TABLE_MIN = 126   # header + three rows of the result tables (px), with a constraint line

class OptimizePage(BasePage):
    title = "Optimizasyon"
    hint = ("Her yanıt için hedefi ve kabul sınırlarını girin. Maksimize: alt sınır < hedef; minimize: hedef < üst "
            "sınır; hedef: alt < hedef < üst. Hata olasılığı, faktörlerdeki sapmalarla (Monte Carlo) bir yanıtın "
            "sınırların dışına çıkma olasılığıdır.")

    def __init__(self, main):
        super().__init__(main)
        self.bad_cells: dict[int, set] = {}
        # the actions sit in the title row: in view at any window size, also when a low window
        # scrolls the page, and the panes keep their height (QA2 D6)
        actions = self.title_actions
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        self.split = split
        self.body.addWidget(split, 1)
        scroll = QScrollArea()
        scroll.setMinimumWidth(LEFT_MIN)
        scroll.setWidgetResizable(True)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 6, 0)
        scroll.setWidget(left)
        split.addWidget(scroll)

        g = QGroupBox("Yanıt hedefleri")
        gl = QVBoxLayout(g)
        self.goal_table = _compact(QTableWidget(0, len(GOAL_COLS)))
        self.goal_table.setHorizontalHeaderLabels(GOAL_COLS)
        set_header_tips(self.goal_table, GOAL_TIPS)
        self.goal_table.itemChanged.connect(self._goals_edited)
        self.goal_table.setMinimumHeight(120)
        gl.addWidget(self.goal_table)
        lv.addWidget(g)

        f = QGroupBox("Faktör sınırları ve Monte Carlo dağılımları (boş sınır = tasarım aralığı)")
        fl = QVBoxLayout(f)
        self.factor_table = _compact(QTableWidget(0, len(FACTOR_COLS)))
        self.factor_table.setHorizontalHeaderLabels(FACTOR_COLS)
        set_header_tips(self.factor_table, FACTOR_TIPS)
        self.factor_table.itemChanged.connect(self._factors_edited)
        self.factor_table.setMinimumHeight(150)
        fl.addWidget(self.factor_table)
        mc = QHBoxLayout()
        self.mc_check = QCheckBox("Hata olasılığını hesapla (Monte Carlo)")
        self.mc_n = QSpinBox()
        self.mc_n.setRange(100, MAX_MC_N)
        self.mc_n.setSingleStep(1000)
        self.mc_seed = QSpinBox()
        self.mc_seed.setRange(0, 2_000_000_000)
        self.noise_check = QCheckBox("Artık gürültüsünü ekle")
        fl.addWidget(self.mc_check)
        for label, w, tip in (("Simülasyon sayısı:", self.mc_n, "mc_n"), ("Tohum:", self.mc_seed, "mc_seed")):
            lab = QLabel(label)
            lab.setToolTip(TIPS[tip])
            w.setToolTip(TIPS[tip])
            mc.addWidget(lab)
            mc.addWidget(w)
        mc.addWidget(self.noise_check)
        mc.addStretch(1)
        fl.addLayout(mc)
        self.mc_check.setToolTip(TIPS["mc_enabled"])
        self.noise_check.setToolTip(TIPS["mc_noise"])
        for w in (self.mc_check, self.noise_check):
            w.toggled.connect(self._mc_edited)
        for w in (self.mc_n, self.mc_seed):
            w.valueChanged.connect(self._mc_edited)
        lv.addWidget(f)

        self.opt_btn = QPushButton("Optimize et")
        self.opt_btn.setObjectName("primary")
        self.opt_btn.setMinimumWidth(150)
        self.opt_btn.clicked.connect(self.run_optimize)
        self.report_btn = QPushButton("Rapor oluştur...")
        self.report_btn.clicked.connect(lambda: self.main.export_report_dialog())
        actions.addWidget(self.report_btn)
        actions.addWidget(self.opt_btn)
        self.opt_reason = reason_label()
        self.opt_reason.setAlignment(Qt.AlignRight)
        self.body.insertWidget(0, self.opt_reason)

        r = keep_wrapped_height(QGroupBox("Sonuç"))
        rl = QVBoxLayout(r)
        form = QFormLayout()
        self.desir_label = plain_label("-")
        self.pof_label = plain_label("-")
        self.desir_label.setObjectName("bigValue")
        self.pof_label.setWordWrap(True)
        self.pof_label.setObjectName("bigValue")
        self.desir_label.setToolTip(TIPS["desirability"])
        self.pof_label.setToolTip(TIPS["pof"])
        form.addRow("Toplam istenebilirlik:", self.desir_label)
        form.labelForField(self.desir_label).setToolTip(TIPS["desirability"])
        scale = QLabel("Ölçek: 0 = tüm hedefler tam karşılandı, -100 = sınırda, daha düşük = sınır dışında.")
        scale.setWordWrap(True)
        scale.setObjectName("pageHint")
        form.addRow(scale)
        form.addRow("Hata olasılığı:", self.pof_label)
        form.labelForField(self.pof_label).setToolTip(TIPS["pof"])
        rl.addLayout(form)
        # the constraints at the optimum (plain text: factor names); hidden without constraints
        self.constraint_label = plain_label()
        self.constraint_label.setWordWrap(True)
        self.constraint_label.setVisible(False)
        rl.addWidget(self.constraint_label)
        tables = QHBoxLayout()
        self.best_table = _compact(QTableWidget())
        self.best_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.pred_table = _compact(QTableWidget())
        self.pred_table.setEditTriggers(QTableWidget.NoEditTriggers)
        for t in (self.best_table, self.pred_table):
            t.setMaximumHeight(150)
            t.setMinimumHeight(RESULT_MIN_HEIGHT)
        tables.addWidget(self.best_table, 2)
        tables.addWidget(self.pred_table, 3)
        rl.addLayout(tables)
        self.result_tables = tables
        self.result_box = r
        r.installEventFilter(self)
        lv.addStretch(1)

        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(6, 0, 0, 0)
        rv.addWidget(r)
        cbar = QHBoxLayout()
        self.c_resp, self.c_x, self.c_y = (name_combo(QComboBox(), 8) for _ in range(3))
        for label, w in (("Yanıt:", self.c_resp), ("X ekseni:", self.c_x), ("Y ekseni:", self.c_y)):
            cbar.addWidget(QLabel(label))
            cbar.addWidget(w, 1)
            w.currentIndexChanged.connect(self.draw_contour)
        rv.addLayout(cbar)
        self.plot_tabs = _FixedTabs()
        self.plot_tabs.setMinimumHeight(PLOT_MIN_HEIGHT)   # a low window scrolls the page instead
        contour_tab = QWidget()
        ct = QVBoxLayout(contour_tab)
        ct.setContentsMargins(0, 0, 0, 0)
        self.contour_canvas = charts.ChartCanvas(contour_tab, 6, 5, PLOT_CANVAS_MIN)
        ct.addWidget(self.contour_canvas, 1)
        self.contour_note = plain_label()
        self.contour_note.setWordWrap(True)
        ct.addWidget(self.contour_note)
        sweet_tab = QWidget()
        st = QVBoxLayout(sweet_tab)
        st.setContentsMargins(0, 0, 0, 0)
        self.sweet_canvas = charts.ChartCanvas(sweet_tab, 6, 4.4, PLOT_CANVAS_MIN)
        self.sweet_canvas.setToolTip(TIPS["sweet_spot"])
        st.addWidget(self.sweet_canvas, 1)
        self.held_table = _compact(QTableWidget(0, 2))
        self.held_table.setHorizontalHeaderLabels(HELD_COLS)
        self.held_table.setMaximumHeight(HELD_MAX)
        self.held_table.setToolTip("<p>Grafikte görünmeyen faktörlerin değeri. Boş bırakılırsa optimum (henüz "
                                   "optimizasyon yoksa tasarımın merkezi) kullanılır.</p>")
        self.held_table.itemChanged.connect(self._held_edited)
        st.addWidget(self.held_table)
        self.sweet_note = plain_label()
        self.sweet_note.setWordWrap(True)
        st.addWidget(self.sweet_note)
        self.plot_tabs.addTab(contour_tab, "Kontur grafiği")
        self.plot_tabs.addTab(sweet_tab, "Sweet spot")
        self.plot_tabs.setTabToolTip(1, TIPS["sweet_spot"])
        rv.addWidget(self.plot_tabs, 1)
        right.setMinimumWidth(RIGHT_MIN)
        split.addWidget(right)
        split.setSizes([640, 540])

    def eventFilter(self, obj, event) -> bool:
        if obj is self.result_box and event.type() == QEvent.Resize:
            # side by side in a wide Sonuç box, stacked in a narrow one: the values stay readable.
            # Two thresholds, so the scroll bar that a taller (stacked) box may bring cannot
            # make the layout flip back and forth.
            w = event.size().width()
            stacked = self.result_tables.direction() == QBoxLayout.TopToBottom
            if not stacked and w < STACK_BELOW:
                self.result_tables.setDirection(QBoxLayout.TopToBottom)
            elif stacked and w > STACK_BELOW + 30:
                self.result_tables.setDirection(QBoxLayout.LeftToRight)
        return super().eventFilter(obj, event)

    # --- project -> widgets -------------------------------------------------------
    def refresh(self) -> None:
        self._loading = True
        self.bad_cells = {}
        p = self.project
        self.goal_table.setRowCount(len(p.responses))
        for i, name in enumerate(p.response_names):
            g = p.goals.get(name, {})
            self.goal_table.setItem(i, 0, name_item(p.label(name)))
            cell_combo(self.goal_table, i, 1, {k: GOAL_LABELS[k] for k in GOALS}, g.get("goal", "none"),
                       self._goals_edited)
            for j, key in ((2, "low"), (3, "target"), (4, "high"), (5, "weight")):
                default = 1 if key == "weight" else None
                self.goal_table.setItem(i, j, item(fmt(g.get(key, default)), editable=True, align_right=True))
            crit = item("", editable=False)
            crit.setFlags(crit.flags() | Qt.ItemIsUserCheckable)
            crit.setCheckState(Qt.Checked if g.get("critical") else Qt.Unchecked)
            self.goal_table.setItem(i, 6, crit)
        cap_columns(self.goal_table, cols=[0])   # long names elided, tooltip in full (QA2 D7)
        limits = p.optimizer.get("limits", {})
        dists = p.optimizer["monte_carlo"].get("distributions", {})
        self.factor_table.setRowCount(len(p.factors))
        for i, fac in enumerate(p.factors):
            name = fac["name"]
            lim = limits.get(name, {})
            d = dists.get(name, {"type": "fixed"})
            self.factor_table.setItem(i, 0, name_item(p.label(name)))
            qual = fac.get("kind") == "categorical"
            for j, key in ((1, "lower"), (2, "upper"), (3, "fixed")):
                v = lim.get(key)
                if qual and key != "fixed":
                    # a qualitative factor has no range: the optimiser tries every level
                    self.factor_table.setItem(i, j, item("", editable=False))
                    continue
                self.factor_table.setItem(i, j, item(v if isinstance(v, str) else fmt(v), editable=True,
                                                     align_right=True))
            if qual:
                # deliberate rich text with the project's level names escaped
                tip = ("<p>Nitel faktör. Seviyeler: " + html.escape(", ".join(factor_levels(fac)))
                       + ". Sabit sütunu boşsa optimizasyon her seviyeyi dener; bir seviye yazarak sabitleyin.</p>")
                for j in range(4):
                    self.factor_table.item(i, j).setToolTip(tip)
            if qual:
                # a level has no spread: only 'Sabit', shown disabled with the reason (QA4 D9; the
                # engine refuses any other distribution for a qualitative factor)
                combo = cell_combo(self.factor_table, i, 4, {"fixed": DIST_LABELS["fixed"]}, "fixed",
                                   self._factors_edited)
                set_reason(combo, None, QUAL_DIST_REASON)
                self.factor_table.setItem(i, 5, item("", editable=False))
                continue
            combo = cell_combo(self.factor_table, i, 4, {k: DIST_LABELS[k] for k in DISTRIBUTIONS},
                               d.get("type", "fixed"), self._factors_edited)
            set_reason(combo, None, None)
            param = d.get("sd") if d.get("type") == "normal" else d.get("half_width")
            self.factor_table.setItem(i, 5, item(fmt(param), editable=True, align_right=True))
        mc = p.optimizer["monte_carlo"]
        self.mc_check.setChecked(bool(mc.get("enabled")))
        self.mc_n.setValue(int(mc.get("n", 10000)))
        self.mc_seed.setValue(int(mc.get("seed") or 0))
        self.noise_check.setChecked(bool(mc.get("residual_noise", True)))
        for combo, names in ((self.c_resp, p.response_names),
                             (self.c_x, [f["name"] for f in p.factors if f.get("kind") != "categorical"]),
                             (self.c_y, [f["name"] for f in p.factors if f.get("kind") != "categorical"])):
            cur = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(names)
            if cur in names:
                combo.setCurrentText(cur)
            combo.blockSignals(False)
        if self.c_y.count() > 1 and self.c_y.currentIndex() == self.c_x.currentIndex():
            self.c_y.setCurrentIndex(1)
        cap_columns(self.factor_table, cols=[0])
        self._loading = False
        self.update_state()
        self.show_result()

    @property
    def held(self) -> dict[str, str]:
        """The sweet spot's held values (factor name -> text as typed), stored in the project
        (``optimizer["held"]``, saved since 1.6): renames, level renames, a removed factor and
        undo reach them through the project (``grids.apply_factor_items``)."""
        return self.project.optimizer.setdefault("held", {})

    def update_state(self) -> None:
        set_reason(self.opt_btn, self.opt_reason, optimize_reason(self.project),
                   "En iyi faktör ayarlarını arar (çok başlangıçlı) ve hata olasılığını hesaplar.")
        set_reason(self.report_btn, None, self.main.report_reason(),
                   "Projenin raporunu HTML veya PDF olarak kaydeder.")

    # --- widgets -> project -----------------------------------------------------
    def _cell(self, table, i, j):
        it = table.item(i, j)
        return it.text().strip() if it else ""

    def _mark_bad(self, table: QTableWidget, cells: set, messages: list[str], title: str) -> None:
        """Highlight cells whose text is not a number (red), clear the others, and tell the
        user once per edit. Bad cells block 'Optimize et' until fixed."""
        self._loading = True
        for i in range(table.rowCount()):
            for j in range(table.columnCount()):
                it = table.item(i, j)
                if it is not None and it.flags() & Qt.ItemIsEditable:
                    it.setBackground(QBrush(QColor(theme.color("bad_bg"))) if (i, j) in cells else QBrush())
        self._loading = False
        self.bad_cells[id(table)] = cells
        if messages:
            self.main.show_message(title, "Şu hücreler sayı olmalı (kırmızı işaretlendi):\n" + "\n".join(messages))

    def _prefill(self, i: int, name: str, goal: str) -> None:
        """A goal just chosen with empty limit cells gets limits suggested from the data."""
        if goal == (self.project.goals.get(name) or {}).get("goal", "none"):
            return
        if any(self._cell(self.goal_table, i, j) for j in (2, 3, 4)):
            return
        limits = default_limits(self.project.numeric_values(name), goal)
        self._loading = True
        for j, key in ((2, "low"), (3, "target"), (4, "high")):
            if key in limits:
                self.goal_table.item(i, j).setText(fmt(limits[key]))
        self._loading = False

    def _goals_edited(self, *_):
        if self._loading:
            return
        self.main.record_undo("yanıt hedefi")
        p = self.project
        bad, cells = [], set()
        for i, name in enumerate(p.response_names):
            combo = self.goal_table.cellWidget(i, 1)
            g = {"goal": combo.currentData() if combo else "none"}
            self._prefill(i, name, g["goal"])
            for j, key in ((2, "low"), (3, "target"), (4, "high"), (5, "weight")):
                try:
                    g[key] = parse_number(self._cell(self.goal_table, i, j))
                except ValueError:
                    g[key] = None
                    cells.add((i, j))
                    bad.append(f"{name} / {GOAL_COLS[j]}: '{self._cell(self.goal_table, i, j)}'")
            if g["weight"] is None:
                g["weight"] = 1.0
            crit = self.goal_table.item(i, 6)
            g["critical"] = bool(crit and crit.checkState() == Qt.Checked)
            p.goals[name] = g
        self.main.mark_dirty(invalidate=False)
        self.main.opt_result = None
        self._mark_bad(self.goal_table, cells, bad, "Geçersiz hedef değeri")
        self.update_state()
        self.main.update_next_steps()
        if not cells:
            self.draw_sweet_spot()

    def _factors_edited(self, *_):
        if self._loading:
            return
        self.main.record_undo("faktör sınırı / dağılımı")
        p = self.project
        limits, dists = {}, {}
        bad, cells = [], set()
        for i, fac in enumerate(p.factors):
            name = fac["name"]
            lim = {}
            for j, key in ((1, "lower"), (2, "upper"), (3, "fixed")):
                text = self._cell(self.factor_table, i, j)
                if text:
                    if fac.get("kind") == "categorical":
                        lim[key] = text
                    else:
                        try:
                            lim[key] = parse_number(text)
                        except ValueError:
                            cells.add((i, j))
                            bad.append(f"{name} / {FACTOR_COLS[j]}: '{text}'")
            if lim:
                limits[name] = lim
            combo = self.factor_table.cellWidget(i, 4)
            kind = (combo.currentData() if combo else None) or "fixed"   # no choice: fixed
            if fac.get("kind") == "categorical":
                kind = "fixed"   # a level has no spread (QA4 D9)
            if kind != "fixed":
                try:
                    v = parse_number(self._cell(self.factor_table, i, 5))
                except ValueError:
                    v = None
                    cells.add((i, 5))
                    bad.append(f"{name} / {FACTOR_COLS[5]}: '{self._cell(self.factor_table, i, 5)}'")
                d = {"type": kind}
                if v is not None:
                    d["sd" if kind == "normal" else "half_width"] = v
                dists[name] = d
        p.optimizer["limits"] = limits
        p.optimizer["monte_carlo"]["distributions"] = dists
        self.main.mark_dirty(invalidate=False)
        self.main.opt_result = None
        self._mark_bad(self.factor_table, cells, bad, "Geçersiz faktör değeri")

    def _mc_edited(self, *_):
        if self._loading:
            return
        self.main.record_undo("Monte Carlo ayarı", "mc")
        self.project.optimizer["monte_carlo"].update(enabled=self.mc_check.isChecked(), n=self.mc_n.value(),
                                                     seed=self.mc_seed.value(),
                                                     residual_noise=self.noise_check.isChecked())
        self.main.mark_dirty(invalidate=False)

    def _held_edited(self, it) -> None:
        if self._loading or it.column() != 1:
            return
        name = self.held_table.item(it.row(), 0).data(Qt.UserRole)
        text = it.text().strip()
        if text == self.held.get(name, ""):
            return
        self.main.record_undo("sabit tutulan değer")
        if text:
            self.held[name] = text
        else:
            self.held.pop(name, None)
        self.main.mark_dirty(invalidate=False)
        self.draw_sweet_spot()

    # --- run ----------------------------------------------------------------
    def _validate_mc(self) -> list[str]:
        errs = []
        for name, d in self.project.optimizer["monte_carlo"].get("distributions", {}).items():
            key = "sd" if d["type"] == "normal" else "half_width"
            if d.get(key) is None or d[key] < 0:
                errs.append(f"{name}: {DIST_LABELS[d['type']]} dağılımı için parametreye pozitif bir değer girin.")
        return errs

    def run_optimize(self) -> None:
        errs = self._validate_mc()
        if any(self.bad_cells.values()):
            errs.insert(0, "Kırmızı işaretli hücrelere sayı girin; bu değerlerle optimizasyon yapılamaz.")
        if errs:
            self.main.show_message("Optimizasyon", "\n".join(errs))
            return
        try:
            snapshot = type(self.project).from_dict(self.project.to_dict())
        except Exception as e:  # noqa: BLE001 - a project the checks refuse: Turkish message, no traceback
            self._failed(e)
            return
        fits = self.main.fits

        def job():
            if fits is not None:
                return fits, engine.run_optimization(snapshot, fits)
            with progress.part(0, 2):   # fit first (half of the progress bar), then optimise
                f = engine.fit_all(snapshot)
            with progress.part(1, 2):
                return f, engine.run_optimization(snapshot, f)

        self.main.run_job("Optimizasyon çalışıyor...", job, self._done, self._failed)

    def _done(self, out) -> None:
        fits, res = out
        if self.main.fits is not fits:
            self.main.set_fits(fits)
        self.main.set_opt_result(res)
        self.main.status(f"Optimizasyon tamamlandı: toplam istenebilirlik {res['desirability']:.2f}")

    def _failed(self, exc) -> None:
        self.main.show_error("Optimizasyon başarısız", exc)

    # --- display --------------------------------------------------------------
    def show_result(self) -> None:
        res = self.main.opt_result
        p = self.project
        if not res:
            self.desir_label.setText("-")
            self.pof_label.setText("-")
            for t in (self.best_table, self.pred_table):
                t.clear()
                t.setRowCount(0)
                t.setColumnCount(0)
            self.contour_canvas.placeholder("Optimizasyon henüz çalıştırılmadı: 'Optimize et' düğmesine basın.")
            self.contour_note.setText("")
            self.constraint_label.setVisible(False)
            for t in (self.best_table, self.pred_table):
                t.setMinimumHeight(0)
            self.draw_sweet_spot()
            return
        self.desir_label.setText(f"{res['desirability']:.2f}")
        mc = res.get("monte_carlo")
        if mc:
            per = ", ".join(f"{k}: %{100 * v:.2f}" for k, v in mc["per_response"].items())
            if "outside_constraints" in mc:
                per += f"; kısıt dışı: %{100 * mc['outside_constraints']:.2f}"
            self.pof_label.setText(f"%{100 * mc['probability_of_failure']:.2f}  (± %{100 * mc['standard_error']:.2f}; "
                                   f"{mc['n']} simülasyon; {per})")
        else:
            self.pof_label.setText("hesaplanmadı (Monte Carlo kapalı)")
        fill_table(self.best_table, ["Faktör", "En iyi ayar"],
                   [[p.label(n), v if isinstance(v, str) else round(float(v), 4)]
                    for n, v in res["x_natural"].items()])
        rows = []
        for n, v in res["predicted"].items():
            g = p.goals.get(n, {})
            score = res["per_response"].get(n)
            rows.append([p.label(n), round(v, 4), GOAL_LABELS.get(g.get("goal", "none")),
                         None if score is None else round(score, 2)])
        fill_table(self.pred_table, ["Yanıt", "Tahmin", "Amaç", "Puan"], rows)
        for t in (self.best_table, self.pred_table):
            cap_columns(t, RESULT_NAME_MAX)   # the values stay in view next to a long name
        cons = engine.constraint_rows(p, res) if res.get("constraints") and p.constraints else []
        self.constraint_label.setText("Kısıtlar optimumda: " + "; ".join(
            f"{text} → {fmt(v, 6)} ({state})" for _, text, v, state in cons))
        self.constraint_label.setVisible(bool(cons))
        # the extra line must not squeeze the result tables below three rows (the chart gives way);
        # without constraints the 1.4 layout is kept exactly
        for t in (self.best_table, self.pred_table):
            t.setMinimumHeight(RESULT_TABLE_MIN if cons else 0)
        self.draw_contour()

    def draw_contour(self, *_):
        if self._loading:
            return
        self.draw_sweet_spot()
        res, fits = self.main.opt_result, self.main.fits
        if not res or not fits:
            return
        resp, fx, fy = self.c_resp.currentText(), self.c_x.currentText(), self.c_y.currentText()
        if resp not in fits:
            self.contour_canvas.placeholder(f"'{resp}' için model yok.")
            return
        if not fx or not fy or fx == fy:
            self.contour_canvas.placeholder("Kontur grafiği için iki farklı sürekli faktör seçin.")
            return
        p = self.project
        try:
            X, Y, Z = engine.contour_grid(p, fits, res, resp, fx, fy)
        except Exception as e:  # noqa: BLE001
            self.main.show_error("Kontur grafiği çizilemedi", e)
            return
        V, shade_note = self._infeasible(fx, fy, res["x_coded"], X.shape[0])
        opt = (res["x_natural"][fx], res["x_natural"][fy])
        self.contour_canvas.plot(charts.contour, X, Y, Z, p.label(fx), p.label(fy),
                                 f"{p.label(resp)}: tahmin kontur grafiği", opt, infeasible=V)
        others = [f"{p.label(n)} = {fmt(v if isinstance(v, str) else float(v), 4)}"
                  for n, v in res["x_natural"].items() if n not in (fx, fy)]
        self.contour_note.setText("Diğer faktörler optimumda sabit: " + (", ".join(others) or "-") + shade_note)

    def _infeasible(self, fx: str, fy: str, base, n: int) -> tuple:
        """Constraint-violation field for a plot and the Turkish sentence that explains its
        shading ('' when nothing is shaded); invalid constraints draw no shading and say why."""
        from doe_gui import texts

        try:
            V = engine.infeasible_field(self.project, fx, fy, base, n)
        except Exception as e:  # noqa: BLE001 - shown in the note, the plot itself still draws
            return None, " " + texts.INFEASIBLE_ERROR_NOTE + texts.error_message(e).split("\n")[0]
        if V is None or not (V > 0).any():
            return V, ""
        return V, " " + (texts.INFEASIBLE_ALL_NOTE if (V > 0).all() else texts.INFEASIBLE_NOTE)

    # --- sweet spot -----------------------------------------------------------
    def _fill_held(self, fx: str, fy: str) -> None:
        p = self.project
        names = [n for n in p.factor_names if n not in (fx, fy)]
        self._loading = True
        self.held_table.setRowCount(len(names))
        for i, n in enumerate(names):
            label = name_item(p.label(n))
            label.setData(Qt.UserRole, n)
            self.held_table.setItem(i, 0, label)
            self.held_table.setItem(i, 1, item(self.held.get(n, ""), editable=True, align_right=True))
        cap_columns(self.held_table, cols=[0])
        self._loading = False
        self.held_table.setVisible(bool(names))

    def draw_sweet_spot(self) -> None:
        fits, res, p = self.main.fits, self.main.opt_result, self.project
        fx, fy = self.c_x.currentText(), self.c_y.currentText()
        self._fill_held(fx, fy)
        self.sweet_note.setText("")
        if not fits:
            self.sweet_canvas.placeholder("Sweet spot için önce Analiz sayfasında modeli uydurun.")
            return
        if optimize_reason(p):
            self.sweet_canvas.placeholder("Sweet spot için hedefler tablosunda en az bir amaç seçin.")
            return
        if not fx or not fy or fx == fy:
            self.sweet_canvas.placeholder("Sweet spot için iki farklı sürekli faktör seçin.")
            return
        try:
            base = engine.held_point(p, res, self.held)
            X, Y, _met, classes, n_goals = engine.sweet_spot_grid(p, fits, fx, fy, base)
        except Exception as e:  # noqa: BLE001 - goal or held-value problem: shown in place
            from doe_gui.texts import error_message

            self.sweet_canvas.placeholder("Sweet spot çizilemedi:\n" + error_message(e).split("\n")[0])
            return
        V, shade_note = self._infeasible(fx, fy, base, X.shape[0])
        point = (res["x_natural"][fx], res["x_natural"][fy]) if res else None
        self.sweet_canvas.plot(charts.sweet_spot, X, Y, classes, n_goals, p.label(fx), p.label(fy),
                               "Sweet spot: karşılanan hedef sayısı", point, infeasible=V)
        fs = engine.factor_set(p)
        nat = fs.to_natural(base.reshape(1, -1))[0]
        others = [f"{p.label(n)} = {fmt(v if isinstance(v, str) else float(v), 4)}"
                  for n, v in zip(fs.names, nat) if n not in (fx, fy)]
        where = "optimumda" if res else "tasarım merkezinde"
        self.sweet_note.setText(f"Diğer faktörler (boş olanlar {where}): " + (", ".join(others) or "-")
                                + shade_note)

    def report_view(self) -> dict:
        """The plot choices the report should repeat (axes, contour response, held values)."""
        return {"response": self.c_resp.currentText(), "fx": self.c_x.currentText(),
                "fy": self.c_y.currentText(), "held": dict(self.held)}
