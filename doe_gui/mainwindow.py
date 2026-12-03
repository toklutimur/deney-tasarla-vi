"""Main window (workbench): menus, a labelled toolbar, the project tree on the left and
tabbed document windows (QMdiArea) on the right; file handling, undo/redo and background jobs."""

from __future__ import annotations

import copy
import importlib
import os
from pathlib import Path

import shiboken6
from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QAction, QBrush, QColor, QIcon, QKeySequence
from PySide6.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog, QFrame, QLabel, QMainWindow,
                               QMdiArea, QMessageBox, QProgressBar, QPushButton, QSizePolicy,
                               QSplitter, QTabBar, QTextBrowser, QToolBar, QTreeWidget, QTreeWidgetItem,
                               QVBoxLayout)

from doe_gui import APP_ID, APP_NAME, FILE_SUFFIX, __version__, icons, theme
from doe_gui.pages.base import NAME_TIP_CHARS, plain_label, plain_tip
from doe_gui.project import Project, safe_file_name
from doe_gui.resources import asset
from doe_gui.start_page import StartPage
from doe_gui.texts import (QUICKSTART_HTML, SECTIONS, STATUS_CANCELLED, STATUS_NOT_SAVED_YET,
                           STATUS_STOPPING, STATUS_SAVED, STATUS_UNSAVED, TIPS, error_message)

MAX_RECENT = 8
MAX_UNDO = 100
TREE_MIN_WIDTH = 160   # px of the Proje tree, never less (QA2 D6)
PROGRESS_STEPS = 1000  # resolution of the status-bar progress bar
# Document windows, built on first use: only the start screen exists at start-up, so the window
# appears before matplotlib, scipy and the engine are imported (cold start of the frozen app).
PAGE_CLASSES = [("doe_gui.start_page", "StartPage"), ("doe_gui.pages.factors_page", "FactorsPage"),
                ("doe_gui.pages.factors_page", "ResponsesPage"), ("doe_gui.pages.worksheet_page", "WorksheetPage"),
                ("doe_gui.pages.analysis_page", "AnalysisPage"), ("doe_gui.pages.optimize_page", "OptimizePage"),
                ("doe_gui.pages.notes_page", "NotesPage")]
PAGE_INDEX = {name: i for i, (_, name) in enumerate(PAGE_CLASSES)}
PAGE_ICONS = ["start", "factors", "responses", "worksheet", "analysis", "optimize", "notes"]
START, FACTORS, RESPONSES, WORKSHEET, ANALYSIS, OPTIMIZE, NOTES = range(len(PAGE_CLASSES))
FILE_FILTER = f"{APP_NAME} projesi (*{FILE_SUFFIX});;Tüm dosyalar (*)"


_ATOMS = frozenset((str, int, float, bool, type(None)))


def copy_state(state: dict) -> dict:
    """A copy of a project's ``vars()`` for the undo stack and the stale-result check. Worksheet
    rows that hold only scalars are copied with ``dict()`` (scalars are immutable), everything
    else with ``deepcopy``: a 5000 x 33 worksheet copies in milliseconds instead of a second
    (QA3 D7). Snapshots are compared with ``==``."""
    out = {}
    for k, v in state.items():
        if k == "worksheet" and isinstance(v, list):
            out[k] = [dict(r) if isinstance(r, dict) and all(type(x) in _ATOMS for x in r.values())
                      else copy.deepcopy(r) for r in v]
        else:
            out[k] = copy.deepcopy(v)
    return out


class MainWindow(QMainWindow):
    def __init__(self, settings: QSettings | None = None, interactive: bool = True):
        super().__init__()
        from doe_gui.workers import TaskRunner

        self.settings = settings or QSettings(QSettings.IniFormat, QSettings.UserScope, APP_ID, APP_ID)
        self.interactive = interactive  # False in tests/self-test: dialogs are recorded, not shown
        self.messages: list[tuple[str, str]] = []
        self.answers: list[str] = []    # non-interactive answers to ``choose`` (tests), first one first
        self.project = Project()
        self.path: Path | None = None
        self._disk_stamp = None         # (mtime_ns, size) of self.path when opened or last saved
        self.dirty = False
        self.fits = None
        self.opt_result = None
        self.tasks = TaskRunner(self)
        self.stale_results = 0
        self.wizard = None
        # undo/redo: snapshots of the project's inputs (label, state); see record_undo()
        self.undo_stack: list[tuple[str, dict]] = []
        self.redo_stack: list[tuple[str, dict]] = []
        self.last_report: Path | None = None
        self.theme_name = theme.ensure(QApplication.instance(), str(self.settings.value("theme", theme.DEFAULT)))
        self._reset_baseline()
        self.tasks.busy_changed.connect(self._busy)
        self.tasks.progress_changed.connect(self._progress)
        icon = asset("deney_tasarla_vi.png")
        if icon.is_file():
            self.setWindowIcon(QIcon(str(icon)))
        self.pages: list = [None] * len(PAGE_CLASSES)
        self.subwindows: list = [None] * len(PAGE_CLASSES)
        self.current_index: int | None = None

        # project tree | tabbed document windows
        self.splitter = QSplitter(Qt.Horizontal)
        tree_panel = QFrame()
        tree_panel.setObjectName("treePanel")
        tv = QVBoxLayout(tree_panel)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(0)
        tree_title = QLabel("Proje")
        tree_title.setObjectName("treeTitle")
        tv.addWidget(tree_title)
        self.tree = QTreeWidget()
        self.tree.setObjectName("projectTree")
        self.tree.setHeaderHidden(True)
        # long names are shortened in the middle (two names sharing a start stay apart) and
        # carry the full text as a plain tooltip, as in the tables (QA3 D10)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        self.tree.setIconSize(QSize(18, 18))
        self.tree.itemClicked.connect(self._tree_clicked)
        self.tree.itemActivated.connect(self._tree_clicked)
        tv.addWidget(self.tree, 1)
        # never collapsed or squeezed by a wide page (QA2 D6): names stay readable at 1024 px
        tree_panel.setMinimumWidth(TREE_MIN_WIDTH)
        self.splitter.addWidget(tree_panel)
        self.mdi = QMdiArea()
        self.mdi.setViewMode(QMdiArea.TabbedView)
        self.mdi.setTabsClosable(True)
        self.mdi.setTabsMovable(True)
        self.mdi.setDocumentMode(True)
        self.mdi.subWindowActivated.connect(self._window_activated)
        self.splitter.addWidget(self.mdi)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setSizes([220, 1180])
        self.setCentralWidget(self.splitter)

        # status bar: project and save state | current window | messages ... progress | version
        self.status_project = plain_label()  # the project name is user data
        self.status_project.setObjectName("statusProject")
        self.status_step = plain_label()
        self.status_step.setObjectName("statusStep")
        self.status_label = QLabel()
        self.status_label.setTextFormat(Qt.PlainText)
        # long status texts must not widen the window
        self.status_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.setTextVisible(False)
        self.progress.setVisible(False)
        self.progress.setObjectName("jobProgress")
        # İptal: stops the running engine job; the project stays as it was (TaskRunner.cancel)
        self.cancel_button = QPushButton("İptal")
        self.cancel_button.setObjectName("cancelJob")
        self.cancel_button.setToolTip(TIPS["cancel_job"])
        self.cancel_button.setShortcut(QKeySequence(Qt.Key_Escape))   # active only while visible
        self.cancel_button.clicked.connect(self.cancel_job)
        self.cancel_button.setVisible(False)
        self.status_version = QLabel(f"{APP_NAME} {__version__}")
        self.status_version.setObjectName("statusVersion")
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        bar.addWidget(self.status_project)
        bar.addWidget(self.status_step)
        bar.addWidget(self.status_label, 1)
        bar.addPermanentWidget(self.progress)
        bar.addPermanentWidget(self.cancel_button)
        bar.addPermanentWidget(self.status_version)
        self._build_menus()
        self._build_toolbar()
        self.pages[START] = StartPage(self)
        self._restyle()
        self.refresh_all()
        self.go_to(START)
        self.resize(1400, 900)

    # --- menus and toolbar ------------------------------------------------------
    def _action(self, text: str, slot, key=None, project: bool = False, icon: str | None = None) -> QAction:
        a = QAction(text, self)
        if key is not None:
            a.setShortcut(key)
        a.triggered.connect(lambda _=False, s=slot: s())
        if project:
            self.project_actions.append(a)  # replaces or rebuilds the project: disabled while a job runs
        if icon:
            a.setData(icon)
        return a

    def _build_menus(self) -> None:
        self.project_actions: list[QAction] = []
        m = self.menuBar().addMenu("&Dosya")
        self.new_action = self._action("&Yeni tasarım (sihirbaz)...", self.new_design, QKeySequence.New, True, "wizard")
        self.open_action = self._action("&Aç...", self.open_project_dialog, QKeySequence.Open, True, "open")
        self.save_action = self._action("&Kaydet", self.save_project, QKeySequence.Save, icon="save")
        for a in (self.new_action, self.open_action, self.save_action,
                  self._action("Farklı kaydet...", self.save_project_as, QKeySequence.SaveAs),
                  self._action("Örnek projeyi aç", self.open_example, None, True, "example")):
            m.addAction(a)
        self.recent_menu = m.addMenu("Son kullanılanlar")
        m.addSeparator()
        self.report_action = self._action("Rapor oluştur (HTML / PDF)...", self.export_report_dialog,
                                          QKeySequence("Ctrl+R"), icon="report")
        m.addAction(self.report_action)
        m.addSeparator()
        m.addAction(self._action("Çı&kış", self.close, QKeySequence.Quit))
        e = self.menuBar().addMenu("Dü&zen")
        self.undo_action = self._action("Geri al", self.undo, QKeySequence.Undo)
        self.redo_action = QAction("Yinele", self)
        self.redo_action.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.redo_action.triggered.connect(lambda: self.redo())
        e.addAction(self.undo_action)
        e.addAction(self.redo_action)
        self._update_undo_actions()
        d = self.menuBar().addMenu("&Tasarım")
        self.wizard_action = self._action("Tasarım sihirbazı (bu projeyi düzenle)...", self.open_wizard, None, True,
                                          "wizard")
        d.addAction(self.wizard_action)
        self.constraint_action = self._action("Deney bölgesi kısıtı ekle", self.add_constraint)
        d.addAction(self.constraint_action)
        v = self.menuBar().addMenu("&Görünüm")
        self.window_actions = []
        for i, name in enumerate(SECTIONS):
            a = self._action(name, lambda i=i: self.go_to(i), icon=PAGE_ICONS[i])
            self.window_actions.append(a)
            v.addAction(a)
        h = self.menuBar().addMenu("&Yardım")
        self.page_help_action = self._action("Bu pencere için yardım", self.toggle_page_help, QKeySequence.HelpContents)
        h.addAction(self.page_help_action)
        h.addAction(self._action("Hızlı başlangıç", self.show_quickstart))
        h.addAction(self._action("Örnek projeyi aç", self.open_example))
        h.addAction(self._action("Hakkında", self.show_about))
        self._rebuild_recent_menu()

    def _build_toolbar(self) -> None:
        tb = QToolBar("Araç çubuğu")
        tb.setObjectName("mainToolbar")
        tb.setMovable(False)
        tb.setIconSize(QSize(24, 24))
        tb.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.toolbar = tb
        self.toolbar_actions: list[QAction] = []
        self.ws_action = self._action("Çalışma tablosu", lambda: self.go_to(WORKSHEET), icon="worksheet")
        self.analysis_action = self._action("Analiz", lambda: self.go_to(ANALYSIS), icon="analysis")
        self.optimize_action = self._action("Optimizasyon", lambda: self.go_to(OPTIMIZE), icon="optimize")
        new = self._action("Yeni tasarım", self.new_design, None, True, "wizard")
        open_ = self._action("Aç", self.open_project_dialog, None, True, "open")
        save = self._action("Kaydet", self.save_project, icon="save")
        report = self._action("Rapor", self.export_report_dialog, icon="report")
        self.toolbar_report = report
        groups = [(new, open_, save), (self.ws_action, self.analysis_action, self.optimize_action), (report,)]
        for g, acts in enumerate(groups):
            if g:
                tb.addSeparator()
            for a in acts:
                tb.addAction(a)
                self.toolbar_actions.append(a)
        tips = {new: "Yeni bir deney tasarımı: sihirbaz amaç, yanıtlar, faktörler ve tasarım seçimini sorar (Ctrl+N).",
                open_: "Kayıtlı bir projeyi (.doeproj) aç (Ctrl+O).", save: "Projeyi kaydet (Ctrl+S).",
                self.ws_action: "Çalışma tablosunu aç: deney planı ve ölçümler.",
                self.analysis_action: "Analiz penceresini aç: model uydurma ve grafikler.",
                self.optimize_action: "Optimizasyon penceresini aç: en iyi ayarlar.",
                report: "Rapor oluştur (HTML / PDF, Ctrl+R)."}
        for a, tip in tips.items():
            a.setToolTip(tip)
        self.addToolBar(Qt.TopToolBarArea, tb)

    # --- theme --------------------------------------------------------------
    def _restyle(self) -> None:
        """Icons and the document-area background in the theme's tokens (one theme since 1.7:
        no switch, so this runs once when the window is built)."""
        t = theme.tokens(self.theme_name)
        for a in self.findChildren(QAction):
            if isinstance(a.data(), str) and a.data() in icons.DRAW:
                a.setIcon(icons.icon(a.data(), theme.icon_color(a.data(), self.theme_name)))
        self.mdi.setBackground(QBrush(QColor(t["mdi"])))
        for i, sub in enumerate(self.subwindows):
            if sub is not None:
                sub.setWindowIcon(icons.icon(PAGE_ICONS[i], theme.icon_color(PAGE_ICONS[i], self.theme_name)))
        if self.pages[START] is not None:
            self.pages[START].restyle()

    def _rebuild_recent_menu(self) -> None:
        self.recent_menu.clear()
        files = self.recent_files()
        if not files:
            a = self.recent_menu.addAction("(boş)")
            a.setEnabled(False)
        for f in files:
            a = self.recent_menu.addAction(f.replace("&", "&&"))   # '&' is a mnemonic marker (QA3 D9)
            a.triggered.connect(lambda _=False, path=f: self.open_project(path))
        if self.pages[START] is not None:
            self.pages[START].refresh()

    # --- project tree --------------------------------------------------------------
    def _update_tree(self) -> None:
        p = self.project
        self.tree.clear()
        root = QTreeWidgetItem([p.name or "Adsız"])  # item text is plain text
        self._tree_tip(root)
        root.setData(0, Qt.UserRole, START)
        root.setIcon(0, icons.icon("start", theme.icon_color("start", self.theme_name)))
        self.tree.addTopLevelItem(root)
        for i in (FACTORS, RESPONSES, WORKSHEET, ANALYSIS, OPTIMIZE, NOTES):
            label = SECTIONS[i]
            if i == FACTORS:
                label += f" ({len(p.factors)})"
            elif i == RESPONSES:
                label += f" ({len(p.responses)})"
            elif i == WORKSHEET and p.worksheet:
                label += f" ({len(p.worksheet)})"
            node = QTreeWidgetItem([label])
            node.setData(0, Qt.UserRole, i)
            node.setIcon(0, icons.icon(PAGE_ICONS[i], theme.icon_color(PAGE_ICONS[i], self.theme_name)))
            root.addChild(node)
            names = p.factor_names if i == FACTORS else p.response_names if i == RESPONSES else []
            for n in names:
                leaf = QTreeWidgetItem([p.label(n)])
                leaf.setData(0, Qt.UserRole, i)
                self._tree_tip(leaf)
                node.addChild(leaf)
        self.tree.expandAll()
        self._select_tree(self.current_index)

    @staticmethod
    def _tree_tip(it: QTreeWidgetItem) -> None:
        if len(it.text(0)) > NAME_TIP_CHARS:
            it.setToolTip(0, plain_tip(it.text(0)))

    def _select_tree(self, index) -> None:
        root = self.tree.topLevelItem(0)
        if root is None or index is None:
            return
        target = root if index == START else next(
            (root.child(k) for k in range(root.childCount()) if root.child(k).data(0, Qt.UserRole) == index), None)
        if target is not None:
            self.tree.blockSignals(True)
            self.tree.setCurrentItem(target)
            self.tree.blockSignals(False)

    def _tree_clicked(self, it, _col=0) -> None:
        index = it.data(0, Qt.UserRole)
        if isinstance(index, int):
            self.go_to(index)

    # --- document windows -----------------------------------------------------------
    def go_to(self, index) -> None:
        """Open (or bring to front) the document window ``index`` (see PAGE_CLASSES)."""
        if not isinstance(index, int) or not 0 <= index < len(PAGE_CLASSES):
            return
        page = self._page_at(index)
        sub = self.subwindows[index]
        if sub is None:
            sub = self.mdi.addSubWindow(page)
            sub.setAttribute(Qt.WA_DeleteOnClose, False)  # closing a tab hides it; the page is kept
            sub.setWindowTitle(SECTIONS[index])
            sub.setWindowIcon(icons.icon(PAGE_ICONS[index], theme.icon_color(PAGE_ICONS[index])))
            page.setEnabled(not self.tasks.busy)
            self.subwindows[index] = sub
        page.show()  # built hidden (see _page_at)
        sub.show()
        self.mdi.setActiveSubWindow(sub)
        self._set_current(index)
        page.refresh()
        page.on_show()
        page.update_next_step()

    def _set_current(self, index: int) -> None:
        self.current_index = index
        bar = self.mdi.findChild(QTabBar)
        if bar is not None:   # the active document tab's top line in the page's accent
            qss = theme.tab_accent_qss(PAGE_ICONS[index], self.theme_name)
            if bar.styleSheet() != qss:
                bar.setStyleSheet(qss)
        self.status_step.setText(f"Pencere: {SECTIONS[index]}")
        self._select_tree(index)

    def _window_activated(self, sub) -> None:
        if sub is None:
            return
        for i, s in enumerate(self.subwindows):
            if s is sub:
                self._set_current(i)
                return

    def current_page(self):
        sub = self.mdi.currentSubWindow()
        for i, s in enumerate(self.subwindows):
            if s is not None and s is sub:
                return self.pages[i]
        return self.pages[self.current_index] if self.current_index is not None else None

    def _page_at(self, index: int):
        if self.pages[index] is None:
            module, name = PAGE_CLASSES[index]
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                page = getattr(importlib.import_module(module), name)(self)
                head = page.findChild(QLabel, "pageTitle")
                if head is not None:   # the bar beside the title in the page's accent (theme.PAGE_ACCENT)
                    head.setProperty("accent", theme.PAGE_ACCENT.get(PAGE_ICONS[index], "violet"))
                page.setParent(self)  # a child of the window from the start (hidden until go_to)
                page.hide()
                self.pages[index] = page
                page.refresh()
            finally:
                QApplication.restoreOverrideCursor()
        return self.pages[index]

    def page(self, cls):
        """The page instance of class ``cls`` (built on first use)."""
        return self._page_at(PAGE_INDEX[cls.__name__])

    def built(self, name: str):
        """The page called ``name`` if it was already built, else None."""
        return self.pages[PAGE_INDEX[name]]

    def page_by_name(self, name: str):
        return self._page_at(PAGE_INDEX[name])

    def refresh_all(self) -> None:
        for p in self.pages:
            if p is not None:
                p.refresh()
        self._update_title()
        self._update_tree()
        self.update_next_steps()

    def mark_dirty(self, invalidate: bool = True, force: bool = False) -> None:
        """After a change of the project: take the undo step, mark it unsaved and (``invalidate``)
        drop the fits and the optimum. A call after an action that changed nothing (Delete on an
        empty cell, a refused value) does none of this (QA4 D11); ``force`` is for undo/redo,
        which compare against the state they restored. Derived responses (a ``formula``) are
        recomputed first, so a new input value and the derived values it changes are one undo
        step (a project without a formula returns at once)."""
        self.project.recompute_derived()
        if not self._capture_undo() and not force:
            return
        self.dirty = True
        if invalidate:
            self.fits = None
            self.opt_result = None
        self._update_title()
        self._update_tree()
        self.update_next_steps()

    # --- guidance: next step, page help ------------------------------------------
    def update_next_steps(self) -> None:
        for p in self.pages:
            if p is not None:
                p.update_next_step()
        reason = self.report_reason()
        self.report_action.setEnabled(not reason)
        if hasattr(self, "toolbar_report"):
            self.toolbar_report.setEnabled(not reason)

    def next_step(self, page=None) -> tuple[str, int | str | None, str]:
        """(Turkish text, window index / "wizard" / None for 'make the report', button text) for
        the first thing the project still lacks. The button is hidden in the target window."""
        p = self.project
        here = PAGE_INDEX.get(type(page).__name__) if page is not None else None

        def go(text: str, index: int):
            return text, index, "" if index == here else f"{SECTIONS[index]} penceresini aç →"

        if not p.factors:
            return ("Yeni tasarım sihirbazını başlatın: amaç, yanıtlar, faktörler ve tasarım adım adım seçilir.",
                    "wizard", "Yeni tasarım sihirbazı →")
        if p.validate_factors():
            return go("Faktör tablosunun altındaki kırmızı uyarıları düzeltin.", FACTORS)
        if not p.responses:
            return go("Yanıtlar penceresinde ölçeceğiniz sonuçları tanımlayın (veya sihirbazı kullanın).", RESPONSES)
        if p.validate_responses():
            return go("Yanıt tablosunun altındaki kırmızı uyarıları düzeltin.", RESPONSES)
        if not p.worksheet:
            return ("Tasarım sihirbazında bir tasarım seçip 'Bitir'e basın: çalışma tablosu oluşturulur.",
                    "wizard", "Tasarım sihirbazı →")
        if not any(p.numeric_count(n) >= 2 for n in p.response_names):
            return go("Deneyleri Çalışma Sırası'na göre yapın ve ölçtüğünüz değerleri çalışma tablosunun yeşil "
                      "başlıklı yanıt sütunlarına girin (eksikler boş kalabilir).", WORKSHEET)
        if self.fits is None:
            return go("Analiz penceresinde 'Modeli uydur' düğmesine basın.", ANALYSIS)
        if not any((p.goals.get(n) or {}).get("goal", "none") != "none" for n in p.response_names):
            return go("Optimizasyon penceresinde en az bir yanıt için amaç seçin (Maksimize / Minimize / Hedef).",
                      OPTIMIZE)
        if self.opt_result is None:
            return go("Optimizasyon penceresinde 'Optimize et' düğmesine basın.", OPTIMIZE)
        return ("Sonuçlar hazır: raporu oluşturun (HTML / PDF) ve projeyi kaydedin (Ctrl+S).", None,
                "Rapor oluştur...")

    def toggle_page_help(self) -> None:
        page = self.current_page()
        if page is not None:
            page.show_help(not page.help_panel.isVisible())

    # --- report ------------------------------------------------------------
    def report_reason(self) -> str | None:
        """Why a report cannot be made yet (None when it can)."""
        if not self.project.factors or self.project.validate_factors():
            return "Rapor için önce geçerli faktörler tanımlayın (Yeni tasarım sihirbazı)."
        return None

    def export_report_dialog(self) -> bool:
        reason = self.report_reason()
        if reason:
            self.show_message("Rapor oluşturulamadı", reason)
            return False
        start = str(self.default_save_path(f"{self.project.name} - rapor" if self.project.name else "", "rapor", ".pdf"))
        path, flt = QFileDialog.getSaveFileName(self, "Rapor oluştur", start,
                                                "PDF belgesi (*.pdf);;Web sayfası (*.html)")
        if not path:
            return False
        if not path.lower().endswith((".pdf", ".html", ".htm")):
            path += ".html" if "html" in flt else ".pdf"
        return self.export_report(path)

    def export_report(self, path) -> bool:
        """Write the report (HTML or PDF, by suffix) for the current project, fits and optimum.
        The charts and HTML (several seconds of matplotlib) are built in the worker thread on a
        snapshot; the file is written in the UI thread. Returns True when the job started;
        ``self.last_report`` is the written path once it finished."""
        reason = self.report_reason()
        if reason:
            self.show_message("Rapor oluşturulamadı", reason)
            return False
        from doe_gui import report

        path = Path(path)
        opt_page = self.built("OptimizePage")
        view = opt_page.report_view() if opt_page is not None else {}
        snapshot, fits, opt = Project.from_dict(self.project.to_dict()), self.fits, self.opt_result
        self.last_report = None

        def done(built):
            # the file is written here, in the UI thread (QTextDocument layout), in small steps with
            # the event loop running between them (the window stays responsive; the document
            # windows stay locked until the last page is written)
            self.status("Rapor dosyası yazılıyor...")
            try:
                self.last_report = yield from report.save_report_steps(*built, path)
            except Exception as e:  # noqa: BLE001 - shown as a Turkish message
                self.show_error("Rapor oluşturulamadı", e)
                return
            self.status(f"Rapor kaydedildi: {path}")

        return self.run_job("Rapor hazırlanıyor...", lambda: report.build_report(snapshot, fits, opt, view),
                            done, lambda e: self.show_error("Rapor oluşturulamadı", e))

    def set_fits(self, fits) -> None:
        self.fits = fits
        self.opt_result = None
        for name, method in (("AnalysisPage", "show_results"), ("OptimizePage", "show_result")):
            page = self.built(name)
            if page is not None:
                getattr(page, method)()
        self._refresh_overview()
        self.update_next_steps()

    def set_opt_result(self, res) -> None:
        self.opt_result = res
        self.page_by_name("OptimizePage").show_result()
        self._refresh_overview()
        self.update_next_steps()

    def _refresh_overview(self) -> None:
        notes = self.built("NotesPage")
        if notes is not None:
            notes.refresh()

    def _update_title(self) -> None:
        name = self.project.name or "Adsız"
        self.setWindowTitle(f"{name}{' *' if self.dirty else ''} — {APP_NAME}")
        state = STATUS_UNSAVED if self.dirty else (STATUS_SAVED if self.path else STATUS_NOT_SAVED_YET)
        self.status_project.setText(f"{name}  ·  {state}")

    def _busy(self, busy: bool, label: str) -> None:
        """While a job runs, the document windows (all editing) and every 'replace the project'
        action are locked; the tree and the tabs stay usable so the user can look around."""
        self.progress.setVisible(busy)
        self.cancel_button.setVisible(busy)
        if busy:
            self.progress.setRange(0, 0)   # indeterminate until the job reports a fraction
        for page in self.pages:
            if page is not None:
                page.setEnabled(not busy)
        for a in self.project_actions:
            a.setEnabled(not busy)
        self.recent_menu.setEnabled(not busy)
        self._update_undo_actions()
        if busy:
            self.status(label)

    def _progress(self, fraction: float) -> None:
        self.progress.setRange(0, PROGRESS_STEPS)
        self.progress.setValue(int(round(PROGRESS_STEPS * min(max(fraction, 0.0), 1.0))))

    def cancel_job(self) -> bool:
        """İptal: stop the running job. Its result never reaches the project (engine jobs work on
        snapshots and the late result is dropped), so the project is exactly as before the run."""
        if not self.tasks.cancel():
            return False
        self.status(STATUS_CANCELLED)
        return True

    def editing_enabled(self) -> bool:
        """False while a background job runs (the document windows are locked)."""
        return all(p.isEnabled() for p in self.pages if p is not None)

    def _state_key(self) -> dict:
        """A copy of the project's content to compare with later (``==``; QA3 D7: a JSON dump of
        a 5000-row worksheet took a second on every job start and finish)."""
        return copy_state(vars(self.project))

    def run_job(self, label: str, fn, on_done, on_error, on_cancel=None) -> bool:
        """Run ``fn`` in the background; apply its result only if the project is still the
        same object with the same content as when the job started (and ``self.fits`` is the
        same object). Otherwise the result is dropped with a status note: results computed from
        an older state must never be shown as the current project's numbers."""
        if self.tasks.busy:
            self.status("Bir hesaplama sürüyor; bitmesini bekleyin.")
            return False
        if self.tasks.stopping:
            self.status(STATUS_STOPPING)
            return False
        project, key, fits = self.project, self._state_key(), self.fits

        def stale() -> bool:
            return self.project is not project or self.fits is not fits or self._state_key() != key

        def done(result):
            if not shiboken6.isValid(self):
                return  # the window was deleted while the job ran: nothing left to show it in
            if stale():
                self.status("Hesaplama sürerken proje değişti; sonuç kullanılmadı. Lütfen yeniden çalıştırın.")
                self.stale_results += 1
                return
            return on_done(result)   # a generator continues in the UI thread (TaskRunner)

        def failed(exc):
            if not shiboken6.isValid(self):
                return
            if stale():
                self.status("Hesaplama sürerken proje değişti; sonuç kullanılmadı.")
                self.stale_results += 1
                return
            on_error(exc)

        self.tasks.run(label, fn, done, failed, on_cancel)
        return True

    def _refuse_while_busy(self) -> bool:
        if self.tasks.busy:
            self.show_message(APP_NAME, "Bir hesaplama sürüyor. Bitince yeniden deneyin.")
            return True
        return False

    def status(self, text: str) -> None:
        self.status_label.setText(text)

    # --- undo / redo -----------------------------------------------------------
    def _snapshot(self) -> dict:
        return copy_state(vars(self.project))

    def _reset_baseline(self) -> None:
        self._baseline = self._snapshot()
        self._pending_undo: tuple[str, str | None] | None = None
        self._last_merge: str | None = None

    def record_undo(self, label: str, merge: str | None = None) -> None:
        """Name the change about to be made (call just before it). The step itself is taken by
        ``mark_dirty``: EVERY change of the project's inputs since the previous step becomes
        an undo step, named or not, so an undo can never silently revert an edit that was not
        part of the step it names. Consecutive edits with the same ``merge`` key (typing a
        name, spinning a setting) form one step."""
        self._pending_undo = (label, merge)

    def _capture_undo(self) -> bool:
        """Take the pending undo step if the project changed since the last one; True if it did."""
        state = self._snapshot()
        if state == self._baseline:
            self._pending_undo = None
            return False
        label, merge = self._pending_undo or ("değişiklik", None)
        self._pending_undo = None
        if not (merge and merge == self._last_merge and self.undo_stack):
            self.undo_stack.append((label, self._baseline))
            del self.undo_stack[:-MAX_UNDO]
        self.redo_stack.clear()
        self._last_merge = merge
        self._baseline = state
        self._update_undo_actions()
        return True

    def _step(self, source: list, target: list, verb: str) -> bool:
        if self._refuse_while_busy():
            return False
        self._capture_undo()  # an edit not yet followed by mark_dirty is a step of its own
        current = self._snapshot()
        while source and source[-1][1] == current:  # a recorded edit that changed nothing
            source.pop()
        if not source:
            self._update_undo_actions()
            return False
        label, state = source.pop()
        target.append((label, current))
        self.project.__dict__.update(copy_state(state))
        self._reset_baseline()
        # fits depend on the data and the model settings only; the optimum also on the goals
        changed = {k for k in state if state[k] != current.get(k)}
        if changed & {"factors", "responses", "worksheet", "fit"}:
            self.mark_dirty(force=True)
        else:
            self.mark_dirty(invalidate=False, force=True)
            if changed & {"goals", "optimizer"}:
                self.opt_result = None
        self.refresh_all()
        self._update_undo_actions()
        self.status(f"{verb}: {label}")
        return True

    def undo(self) -> bool:
        return self._step(self.undo_stack, self.redo_stack, "Geri alındı")

    def redo(self) -> bool:
        return self._step(self.redo_stack, self.undo_stack, "Yinelendi")

    def clear_undo(self) -> None:
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._update_undo_actions()

    def _update_undo_actions(self) -> None:
        if not hasattr(self, "undo_action"):
            return
        busy = self.tasks.busy
        for action, stack, verb in ((self.undo_action, self.undo_stack, "Geri al"),
                                    (self.redo_action, self.redo_stack, "Yinele")):
            action.setEnabled(bool(stack) and not busy)
            action.setText(f"{verb}: {stack[-1][0]}" if stack else verb)

    # --- dialogs (recorded instead of shown when not interactive) -----------------
    def show_message(self, title: str, text: str) -> None:
        self.messages.append((title, text))
        if self.interactive:
            box = self._box(QMessageBox.Warning, title, text)
            box.exec()
            box.deleteLater()

    def _box(self, icon, title: str, text: str) -> QMessageBox:
        """Message box with plain-text content (messages quote user and file data); in front of
        the wizard while it is open."""
        parent = self.wizard if self.wizard is not None and self.wizard.isVisible() else self
        box = QMessageBox(icon, title, "", parent=parent)
        box.setTextFormat(Qt.PlainText)
        box.setText(text)
        return box

    def show_error(self, title: str, exc: BaseException) -> None:
        self.show_message(title, error_message(exc))

    def confirm(self, text: str) -> bool:
        if not self.interactive:
            self.messages.append(("Onay", text))
            return True
        box = self._box(QMessageBox.Question, APP_NAME, text)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
        box.exec()
        yes = box.standardButton(box.clickedButton()) == QMessageBox.Yes
        box.deleteLater()  # on-demand dialogs must not stay alive as children of the window
        return yes

    def ask(self, text: str, yes_text: str, no_text: str) -> bool:
        """A question with Turkish button texts (``yes_text`` does it, ``no_text`` is the safe
        default, also for Escape). Recorded and answered yes when not interactive, as ``confirm``."""
        if not self.interactive:
            self.messages.append(("Onay", text))
            return True
        box = self._box(QMessageBox.Question, APP_NAME, text)
        yes = box.addButton(yes_text, QMessageBox.DestructiveRole)
        no = box.addButton(no_text, QMessageBox.RejectRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        answer = box.clickedButton() is yes
        box.deleteLater()
        return answer

    def choose(self, text: str, options: list[tuple[str, str]], default: str) -> str:
        """A question with several Turkish buttons (``options``: key, button text); returns the
        key of the one clicked, ``default`` for Escape. Not interactive: recorded, and answered
        with the next of ``self.answers`` or else the first option (as ``ask`` says yes)."""
        if not self.interactive:
            self.messages.append(("Soru", text))
            return self.answers.pop(0) if self.answers else options[0][0]
        box = self._box(QMessageBox.Question, APP_NAME, text)
        buttons = {box.addButton(label, QMessageBox.AcceptRole if key != default else QMessageBox.RejectRole): key
                   for key, label in options}
        escape = next(b for b, k in buttons.items() if k == default)
        box.setDefaultButton(escape)
        box.setEscapeButton(escape)
        box.exec()
        answer = buttons.get(box.clickedButton(), default)
        box.deleteLater()
        return answer

    @staticmethod
    def _stamp(path) -> tuple | None:
        try:
            st = os.stat(path)
        except OSError:
            return None
        return st.st_mtime_ns, st.st_size

    def changed_on_disk(self) -> bool:
        """True when the project's file was written by someone else (another window or
        program) since this window opened or saved it (QA4 D10). A file that is gone counts as
        unchanged: saving recreates it and overwrites nothing."""
        if self.path is None or self._disk_stamp is None:
            return False
        now = self._stamp(self.path)
        return now is not None and now != self._disk_stamp

    def maybe_save(self) -> bool:
        """True when it is fine to drop the current project."""
        if not self.dirty or not self.interactive:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setTextFormat(Qt.PlainText)
        box.setWindowTitle(APP_NAME)
        box.setText(f"'{self.project.name}' projesinde kaydedilmemiş değişiklikler var.")
        box.setInformativeText("Değişiklikleri kaydetmek istiyor musunuz?")
        save = box.addButton("Kaydet", QMessageBox.AcceptRole)
        discard = box.addButton("Kaydetme", QMessageBox.DestructiveRole)
        box.addButton("İptal", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()
        if clicked is save:
            return self.save_project()
        return clicked is discard

    # --- design wizard ------------------------------------------------------------
    def new_design(self):
        """Start a new design: an empty project (after asking to save the current one, unless it
        is still empty) and the wizard on it."""
        if self._refuse_while_busy():
            return None
        p = self.project
        if p.factors or p.responses or p.worksheet:
            if not self.maybe_save():
                return None
            self.set_project(Project(), None)
        return self.open_wizard()

    def open_wizard(self):
        """The design wizard on a copy of the open project (pre-filled from it). Modal when
        interactive; tests and screenshots get the dialog shown non-modally and drive it."""
        if self._refuse_while_busy():
            return None
        from doe_gui.wizard import DesignWizard

        self.discard_wizard()
        self.wizard = DesignWizard(self)
        if self.interactive:
            self.wizard.exec()
            return self.wizard
        self.wizard.show()
        return self.wizard

    def discard_wizard(self) -> None:
        """Delete the previous wizard dialog now (not deleteLater: outside an event loop, e.g. in
        tests, pending deletes pile up and every theme switch re-polishes all of them). Safe:
        the wizard cannot be re-opened while one of its jobs runs (_refuse_while_busy)."""
        old, self.wizard = self.wizard, None
        if old is not None:
            if shiboken6.isValid(old):
                old.skip_confirm = True   # deleting is not the user's Kapat: no question
                old.close()
                shiboken6.delete(old)

    def apply_wizard(self, wizard_project: Project, result: dict) -> None:
        """Bitir: one undo step 'Tasarım sihirbazı' that takes the wizard's factors, responses,
        goals, constraints and design settings and the generated worksheet, then opens the worksheet."""
        from doe_gui import engine

        self.record_undo("Tasarım sihirbazı")
        p, w = self.project, Project.from_dict(wizard_project.to_dict())
        p.factors, p.responses, p.goals = w.factors, w.responses, w.goals
        p.design, p.optimizer, p.constraints = w.design, w.optimizer, w.constraints
        # per-response models follow factor/response renames made in the wizard (grids.update_models)
        p.fit["models"] = w.fit.get("models") or {}
        p.design.pop("imported", None)  # the worksheet is now a generated design, not an imported one
        model = result["request"].get("model")
        if model:
            p.fit["model"] = model  # the analysis fits the model the design was chosen for
        engine.apply_design(p, result)
        self.mark_dirty()
        self.refresh_all()
        self.go_to(WORKSHEET)
        self.status(" ".join([f"Tasarım oluşturuldu: {len(result['rows'])} deney. Deneyleri Çalışma Sırası'na "
                              "göre yapın.", *engine.design_notes(result)]))

    def add_constraint(self) -> bool:
        """Tasarım → Deney bölgesi kısıtı ekle: open the Faktörler window and add a constraint row
        there (one undo step). The constraint section is shown only while the project has one."""
        from doe_gui.project import MAX_CONSTRAINTS

        if not any(f.get("kind", "continuous") != "categorical" for f in self.project.factors):
            self.show_message("Kısıt eklenemedi", "Kısıt için önce en az bir nicel faktör tanımlayın.")
            return False
        if len(self.project.constraints) >= MAX_CONSTRAINTS:
            self.show_message("Kısıt eklenemedi", f"En çok {MAX_CONSTRAINTS} kısıt girilebilir.")
            return False
        self.go_to(FACTORS)
        page = self.page_by_name("FactorsPage")
        page.constraints.add_constraint()
        page.refresh()
        return True

    def generate_design(self) -> bool:
        """Rebuild the worksheet from the current design settings (``project.design``) in the
        background, without the wizard (same path as the wizard's Bitir). Measured responses are
        replaced; the caller confirms."""
        from doe_gui import engine

        snapshot = Project.from_dict(self.project.to_dict())
        return self.run_job("Tasarım oluşturuluyor...", lambda: engine.generate_design(snapshot),
                            lambda result: self.apply_wizard(snapshot, result),
                            lambda e: self.show_error("Tasarım oluşturulamadı", e))

    # --- file operations ---------------------------------------------------
    def set_project(self, project: Project, path: Path | None) -> None:
        """Show ``project``; if any window fails to display it, the previous project is restored
        and the error re-raised (callers turn it into a Turkish message)."""
        old = (self.project, self.path, self.dirty, self.fits, self.opt_result)
        self.project = project
        self.path = Path(path) if path else None
        self._disk_stamp = self._stamp(self.path) if self.path else None
        self.dirty = False
        self.fits = None
        self.opt_result = None
        self.clear_undo()
        self._reset_baseline()
        try:
            self.refresh_all()
        except Exception:
            self.project, self.path, self.dirty, self.fits, self.opt_result = old
            self._reset_baseline()
            self.refresh_all()
            raise

    def new_project(self) -> bool:
        if self._refuse_while_busy() or not self.maybe_save():
            return False
        self.set_project(Project(), None)
        self.go_to(START)
        self.status("Yeni proje: 'Yeni tasarım (sihirbaz)' ile başlayın.")
        return True

    def open_project_dialog(self) -> None:
        if self._refuse_while_busy() or not self.maybe_save():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Proje aç", str(self._last_dir()), FILE_FILTER)
        if path:
            self.open_project(path, ask=False)

    def open_project(self, path, ask: bool = True) -> bool:
        if self._refuse_while_busy() or (ask and not self.maybe_save()):
            return False
        try:
            project = Project.load(path)
            self.set_project(project, Path(path))
        except Exception as e:  # noqa: BLE001 - any failure keeps the current project
            self.show_error("Proje açılamadı", e)
            self._forget_recent(str(path))
            return False
        self._add_recent(str(Path(path).resolve()))
        self.go_to(WORKSHEET if self.project.worksheet else START)
        self.status(f"Proje açıldı: {path}")
        return True

    def save_project(self) -> bool:
        if self.path is None:
            return self.save_project_as()
        if self.changed_on_disk():
            answer = self.choose(
                f"Proje dosyası, siz açtıktan veya son kaydettikten sonra başka bir pencere ya da program "
                f"tarafından değiştirildi:\n{self.path}\n\nÜzerine yazarsanız oradaki değişiklikler kaybolur. "
                "Projeyi başka bir adla kaydedebilirsiniz.",
                [("overwrite", "Üzerine yaz"), ("save_as", "Farklı kaydet..."), ("cancel", "Vazgeç")], "cancel")
            if answer == "cancel":
                self.status("Kaydedilmedi: dosya başka bir yerde değiştirilmiş.")
                return False
            if answer == "save_as":
                return self.save_project_as()
        return self.save_to(self.path)

    def save_project_as(self) -> bool:
        start = str(self.default_save_path(self.project.name, "proje", FILE_SUFFIX))
        path, _ = QFileDialog.getSaveFileName(self, "Projeyi kaydet", start, FILE_FILTER)
        if not path:
            return False
        if not path.lower().endswith(FILE_SUFFIX):
            path += FILE_SUFFIX
        return self.save_to(Path(path))

    def save_to(self, path: Path) -> bool:
        try:
            self.project.save(path)
        except Exception as e:  # noqa: BLE001
            self.show_error("Proje kaydedilemedi", e)
            return False
        self.path = Path(path)
        self._disk_stamp = self._stamp(self.path)
        self.dirty = False
        self._add_recent(str(self.path.resolve()))
        # a save changes the title, the tree and the overview, not the data: no page rebuild and
        # no chart redraw (QA4 D2: 5.6 s on a 2000-row sheet)
        self._update_title()
        self._update_tree()
        self.update_next_steps()
        self._refresh_overview()
        self.status(f"Kaydedildi: {path}")
        return True

    def open_example(self) -> bool:
        if self._refuse_while_busy() or not self.maybe_save():
            return False
        try:
            from doe_gui import engine

            project = engine.example_project()
            self.set_project(project, None)
        except Exception as e:  # noqa: BLE001
            self.show_error("Örnek proje açılamadı", e)
            return False
        self.dirty = False
        self.go_to(WORKSHEET)
        self.status("Örnek proje yüklendi: tasarım ve simüle ölçümler hazır. Analiz penceresine geçebilirsiniz.")
        return True

    # --- recent files --------------------------------------------------------
    def recent_files(self) -> list[str]:
        v = self.settings.value("recent_files", [])
        if isinstance(v, str):
            v = [v]
        return [str(x) for x in (v or [])]

    def _store_recent(self, files: list[str]) -> None:
        self.settings.setValue("recent_files", files[:MAX_RECENT])
        self.settings.sync()
        self._rebuild_recent_menu()

    def _add_recent(self, path: str) -> None:
        files = [f for f in self.recent_files() if f != path]
        self._store_recent([path] + files)
        self.settings.setValue("last_dir", str(Path(path).parent))

    def _forget_recent(self, path: str) -> None:
        self._store_recent([f for f in self.recent_files() if f != path])

    def default_save_path(self, name: str, fallback: str, suffix: str) -> Path:
        """Absolute default path for a save dialog (QA3 D8): the project's folder when it has
        been saved, else the last used folder (``_last_dir``: Documents at first); the file
        name is the project name made valid for Windows (``safe_file_name``)."""
        folder = self.path.parent if self.path is not None and self.path.parent.is_dir() else self._last_dir()
        return folder.absolute() / (safe_file_name(name, fallback) + suffix)

    def _last_dir(self) -> Path:
        d = self.settings.value("last_dir", "")
        return Path(d) if d and Path(d).is_dir() else Path.home() / "Documents"

    # --- help ------------------------------------------------------------
    def show_quickstart(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Hızlı başlangıç")
        v = QVBoxLayout(dlg)
        b = QTextBrowser()
        b.setHtml(QUICKSTART_HTML)
        v.addWidget(b)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(dlg.reject)
        bb.button(QDialogButtonBox.Close).setText("Kapat")
        v.addWidget(bb)
        dlg.resize(640, 520)
        dlg.exec()
        dlg.deleteLater()

    def show_about(self):
        """Yardım > Hakkında: the credits dialog (``doe_gui.about``); returns it (shown modally
        when interactive)."""
        from doe_gui.about import about_dialog

        dlg = about_dialog(self)
        if self.interactive:
            dlg.exec()
            dlg.deleteLater()
        return dlg

    def closeEvent(self, event) -> None:
        if self.maybe_save():
            self.tasks.cancel()   # a running job's result has no window left to go to
            self.discard_wizard()
            event.accept()
        else:
            event.ignore()
