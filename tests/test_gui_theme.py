"""Theme tests: contrast of every text/background pair (WCAG 2.x), no empty or unreadable
buttons, visible form labels, inputs in theme colours, and the same look under a dark OS
palette (the 1.1 bug: under Windows dark mode the buttons were white text on white).

Readability is checked on rendered pixels, not only on the configured colours: a widget is
grabbed, its most frequent colour is the background and the colour with the highest contrast
against it is the text.
"""

import os
import re

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPalette  # noqa: E402
from PySide6.QtWidgets import (QCheckBox, QFormLayout, QLabel, QLineEdit, QListWidget, QPlainTextEdit,  # noqa: E402
                               QPushButton, QToolButton, QTreeWidget)

from doe_gui import theme  # noqa: E402
from gui_support import dispose, flush_deletes  # noqa: E402
from doe_gui.app import make_app  # noqa: E402
from doe_gui.mainwindow import MainWindow  # noqa: E402
from doe_gui.texts import SECTIONS  # noqa: E402

WIDGET_CLASSES = ["QPushButton", "QLineEdit", "QTextEdit", "QPlainTextEdit", "QComboBox", "QSpinBox",
                  "QDoubleSpinBox", "QCheckBox", "QRadioButton", "QTableView", "QTableWidget", "QHeaderView",
                  "QListWidget", "QTreeView", "QTabWidget", "QTabBar", "QGroupBox", "QScrollBar", "QToolTip",
                  "QMenu", "QMenuBar", "QMessageBox", "QDialog", "QSplitter", "QProgressBar", "QStatusBar",
                  "QToolButton", "QComboBox QAbstractItemView"]


def _flush_deleted():
    """Really delete closed windows (deleteLater needs an event loop): every theme switch
    re-polishes all live widgets, so leftovers from earlier tests make it slow."""
    flush_deletes()


@pytest.fixture(scope="module")
def app():
    a = make_app()
    _flush_deleted()
    yield a
    theme.apply(a, theme.DEFAULT)


def _window(tmp_path, name):
    settings = QSettings(str(tmp_path / f"settings-{name}.ini"), QSettings.IniFormat)
    settings.setValue("theme", name)
    w = MainWindow(settings=settings, interactive=False)
    w.resize(1400, 900)
    w.show()
    return w


def _close(w):
    dispose(w)


def _image(widget) -> np.ndarray:
    img = widget.grab().toImage().convertToFormat(QImage.Format_RGB32)
    w, h = img.width(), img.height()
    arr = np.frombuffer(img.constBits(), dtype=np.uint32, count=img.bytesPerLine() * h // 4)
    return arr.reshape(h, img.bytesPerLine() // 4)[:, :w] & 0xFFFFFF


_shots: dict = {}


def _pixels(widget, margin=0) -> np.ndarray:
    """The widget as it appears in its window (transparent widgets show their parent's
    background), cropped by ``margin`` pixels. One window grab per window state."""
    win = widget.window()
    key = id(win)
    if key not in _shots:
        _shots[key] = (_image(win), win.devicePixelRatioF())
    full, dpr = _shots[key]
    top_left = widget.mapTo(win, widget.rect().topLeft())
    x0, y0 = int(top_left.x() * dpr), int(top_left.y() * dpr)
    arr = full[y0:y0 + int(widget.height() * dpr), x0:x0 + int(widget.width() * dpr)]
    h, w = arr.shape
    if margin and h > 2 * margin and w > 2 * margin:
        arr = arr[margin:h - margin, margin:w - margin]
    return arr


def _fresh():
    _shots.clear()


def _on_screen(w, widget) -> bool:
    """Visible and not inside a document window that another tab covers (in the tabbed
    QMdiArea the windows behind the current tab stay 'visible' to Qt)."""
    if not widget.isVisibleTo(w) or widget.window() is not w:
        return False
    from PySide6.QtWidgets import QMdiSubWindow

    parent = widget.parent()
    while parent is not None and not isinstance(parent, QMdiSubWindow):
        parent = parent.parent()
    return parent is None or parent is w.mdi.currentSubWindow()


def _hex(v) -> str:
    return f"#{int(v):06x}"


def rendered_contrast(widget, margin=0) -> tuple[float, str, str]:
    """(ratio, background, text colour) of the rendered widget.

    A flat widget: the most frequent colour is the background. A gradient (2.0's primary
    buttons) has no dominant colour (every column differs, so the text would win the count):
    then the background is every colour of the top and bottom pixel rows (above and below the
    text) and the result is the worst of them, so the text must be readable on each end."""
    px = _pixels(widget, margin)
    values, counts = np.unique(px, return_counts=True)
    candidates = [_hex(v) for v, n in zip(values, counts) if n >= 3]
    if counts.max() >= 0.3 * px.size:
        bg = _hex(values[np.argmax(counts)])
        fg = max(candidates, key=lambda c: theme.contrast_ratio(c, bg))
        return theme.contrast_ratio(fg, bg), bg, fg
    edge = {_hex(v) for v in np.concatenate([px[0], px[-1]])}
    mid = sorted(edge, key=theme.relative_luminance)[len(edge) // 2]
    fg = max(candidates, key=lambda c: theme.contrast_ratio(c, mid))
    bg = min(edge, key=lambda c: theme.contrast_ratio(fg, c))
    return theme.contrast_ratio(fg, bg), bg, fg


def readable(widget, role, need: float, margin=0) -> tuple[bool, tuple]:
    """The widget's resolved text colour against its rendered background must reach ``need``,
    and the rendered pixels themselves at least 3:1 (the text is really drawn in that colour;
    thin antialiased glyphs such as '10' never reach the full ink colour on every pixel)."""
    pixel_ratio, bg, fg = rendered_contrast(widget, margin)
    text = widget.palette().color(role).name()
    ratio = theme.contrast_ratio(text, bg)
    return ratio >= need and pixel_ratio >= min(3.0, need), (round(ratio, 2), round(pixel_ratio, 2), text, fg, bg)


def _dark_os_palette() -> QPalette:
    """What Windows in dark mode hands to Qt (as in the user's screenshot)."""
    p = QPalette()
    for role, c in ((QPalette.Window, "#202020"), (QPalette.WindowText, "#ffffff"), (QPalette.Base, "#2b2b2b"),
                    (QPalette.AlternateBase, "#333333"), (QPalette.Text, "#ffffff"),
                    (QPalette.Button, "#3a3a3a"), (QPalette.ButtonText, "#ffffff"),
                    (QPalette.ToolTipBase, "#2b2b2b"), (QPalette.ToolTipText, "#ffffff"),
                    (QPalette.Highlight, "#0078d4"), (QPalette.HighlightedText, "#ffffff"),
                    (QPalette.PlaceholderText, "#a0a0a0")):
        p.setColor(role, QColor(c))
    return p


# --- configured colours ----------------------------------------------------------------
def test_contrast_ratio_matches_published_values():
    # WCAG 2.x reference values: black/white 21:1, #777 on white 4.48:1, #767676 on white 4.54:1
    assert theme.contrast_ratio("#000000", "#ffffff") == pytest.approx(21.0)
    assert theme.contrast_ratio("#777777", "#ffffff") == pytest.approx(4.48, abs=0.01)
    assert theme.contrast_ratio("#767676", "#ffffff") == pytest.approx(4.54, abs=0.01)
    assert theme.contrast_ratio("#ffffff", "#ffffff") == pytest.approx(1.0)


@pytest.mark.parametrize("name", theme.NAMES)
def test_every_text_pair_meets_wcag_aa(name):
    t = theme.tokens(name)
    failing = [(what, t[fg], t[bg], round(theme.contrast_ratio(t[fg], t[bg]), 2), minimum)
               for what, fg, bg, minimum in theme.contrast_pairs(name)
               if theme.contrast_ratio(t[fg], t[bg]) < minimum]
    assert not failing


@pytest.mark.parametrize("name", theme.NAMES)
def test_stylesheet_uses_only_theme_colours_and_covers_every_widget_class(name):
    qss = theme.stylesheet(name)
    literals = set(re.findall(r"#[0-9a-fA-F]{6}\b", qss))
    assert literals <= set(theme.tokens(name).values())
    for cls in WIDGET_CLASSES:
        rule = re.search(re.escape(cls) + r"[^{}]*\{([^}]*)\}", qss)
        assert rule, cls
    rules = [([sel.strip() for sel in sels.split(",")], body) for sels, body in re.findall(r"([^{}]+)\{([^}]*)\}",
                                                                                        re.sub(r"/\*.*?\*/", "", qss))]
    for cls in ("QPushButton", "QLineEdit", "QPlainTextEdit", "QTextEdit", "QComboBox", "QSpinBox", "QListWidget",
                "QTableWidget", "QGroupBox", "QStatusBar", "QMenu", "QMenuBar", "QToolTip", "QHeaderView::section",
                "QTabBar::tab", "QComboBox QAbstractItemView", "QProgressBar"):
        body = " ".join(b for sels, b in rules if cls in sels)
        assert re.search(r"(^|[\s;])color:", body) and "background" in body, cls


def test_report_charts_are_printed_on_white(app):
    """The app is dark, the report's charts use the "print" style: white paper, dark text."""
    from doe_gui import charts, engine

    fits = engine.fit_all(engine.example_project())
    theme.apply(app, theme.DEFAULT)
    img = QImage.fromData(charts.figure_png(charts.summary_of_fit, fits), "PNG").convertToFormat(QImage.Format_RGB32)
    assert img.pixelColor(1, 1).name() == theme.CHARTS["print"]["bg"] == "#ffffff"
    assert theme.CHARTS["print"]["bg"] != theme.CHARTS[theme.DEFAULT]["bg"]


def test_report_colours_are_tokens_and_readable():
    from doe_gui import report

    assert set(re.findall(r"#[0-9a-fA-F]{6}\b", report.CSS)) <= set(theme.REPORT.values())
    r = theme.REPORT
    failing = [(what, round(theme.contrast_ratio(r[fg], r[bg]), 2)) for what, fg, bg, minimum in theme.report_pairs()
               if theme.contrast_ratio(r[fg], r[bg]) < minimum]
    assert not failing


@pytest.mark.parametrize("style", sorted(theme.CHARTS))
def test_chart_series_are_visible_and_distinguishable(style):
    """Every series colour reaches 3:1 against the chart background (WCAG 1.4.11, graphical
    objects) and the four summary-of-fit bars differ from each other in hue or lightness."""
    import colorsys

    st = theme.CHARTS[style]
    series = [st["point"], st["ref"], st["star"], *st["sof"].values()]
    assert not [c for c in series if theme.contrast_ratio(c, st["bg"]) < 3.0]
    sof = list(st["sof"].values())
    hls = [colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))) for c in sof]
    for a in range(len(sof)):
        for b in range(a + 1, len(sof)):
            dh = min(abs(hls[a][0] - hls[b][0]), 1 - abs(hls[a][0] - hls[b][0]))
            assert dh >= 0.08 or abs(hls[a][1] - hls[b][1]) >= 0.2, (sof[a], sof[b])
    assert st["cmap"] == "plasma"
    assert theme.contrast_ratio(st["contour_line"], "#0d0887") >= 3.0   # plasma's darkest colour
    series = st["series"]   # the categorical palette: 6 distinct hues, each 3:1 on the background
    assert len(set(series)) == 6 and all(theme.contrast_ratio(c, st["bg"]) >= 3.0 for c in series)
    hues = sorted(colorsys.rgb_to_hls(*(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)))[0] for c in series)
    assert min(min(b - a for a, b in zip(hues, hues[1:])), 1 - hues[-1] + hues[0]) >= 0.04


def test_every_theme_name_resolves_to_the_one_theme():
    """1.7 keeps one theme: names written by 1.2-1.6 settings (classic, light, dark) and unknown
    or empty ones all resolve to it."""
    assert theme.NAMES == (theme.DEFAULT,) == ("dark",)
    assert set(theme.THEMES) == {"dark"}
    for name in ("classic", "light", "dark", "", None, "nonsense"):
        assert theme.normalize(name) == "dark"
        assert theme.tokens(name) is theme.THEMES["dark"]
        assert theme.stylesheet(name) == theme.stylesheet("dark")


def test_no_colour_literal_outside_the_theme_module():
    """Every colour of the GUI is a token of doe_gui/theme.py."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "doe_gui"
    pattern = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|Qt\.(white|black|red|green|blue|gray|darkGray|lightGray)\b"
                         r"|colou?rs?=['\"][a-z]+['\"]|(face|edge)color=['\"][a-z]+['\"]")
    hits = [f"{f.relative_to(root)}:{n}" for f in root.rglob("*.py") if f.name != "theme.py"
            for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1) if pattern.search(line)]
    assert not hits, hits


@pytest.mark.parametrize("chart", ["residual_normal_plot", "coefficient_plot"])
def test_y_labels_are_not_clipped_in_a_low_pane(app, chart):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from doe_gui import charts, engine

    fr = engine.fit_all(engine.example_project())["Yield"]
    fig = Figure(figsize=(6, 1.7), dpi=100, layout="constrained")  # a low chart pane
    FigureCanvasAgg(fig)
    getattr(charts, chart)(fig, fr, "Yield (%)")
    fig.canvas.draw()
    box, page = fig.axes[0].yaxis.label.get_window_extent(), fig.bbox
    assert box.y0 >= page.y0 and box.y1 <= page.y1 and box.x0 >= page.x0


def test_icons_are_distinct(app):
    from doe_gui import icons

    images = [icons.pixmap(name, "#ffffff").toImage() for name in icons.DRAW]
    assert all(not im.isNull() for im in images)
    assert len({bytes(im.constBits()) for im in images}) == len(icons.DRAW)


ICON_NAMES = {"start", "wizard", "open", "save", "factors", "responses", "worksheet", "analysis",
              "optimize", "report", "notes", "example", "screening", "characterization", "rsm", "robustness"}


def _alpha(img) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_ARGB32)
    arr = np.frombuffer(img.constBits(), dtype=np.uint32, count=img.bytesPerLine() * img.height() // 4)
    return (arr.reshape(img.height(), img.bytesPerLine() // 4)[:, :img.width()] >> 24) & 0xFF


@pytest.mark.parametrize("size", [16, 24, 28, 40, 48])
def test_icons_keep_their_names_stay_inside_and_share_one_stroke(app, size):
    """Every name the call sites use exists; no icon touches the edge of its canvas (nothing
    clipped); one pen width per size for the whole set, 1.25-2.5 px (same optical weight)."""
    from doe_gui import icons

    assert set(icons.DRAW) == ICON_NAMES
    for name in icons.DRAW:
        a = _alpha(icons.pixmap(name, "#ffffff", size).toImage())
        assert a.any(), name
        edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
        assert edge.max() < 128, (name, size)   # the outer device pixel stays (almost) empty
    assert 1.25 <= icons.stroke_px(size) <= 2.5


def test_disabled_icons_are_drawn_in_the_disabled_colour(app):
    from PySide6.QtGui import QIcon

    from doe_gui import icons

    ic = icons.icon("save", theme.color("icon"))
    img = ic.pixmap(24, 24, QIcon.Disabled, QIcon.Off).toImage().convertToFormat(QImage.Format_ARGB32)
    inked = {img.pixelColor(x, y).name() for x in range(img.width()) for y in range(img.height())
             if img.pixelColor(x, y).alpha() == 255}
    assert inked == {theme.color("disabled_fg")}


# --- rendered window ---------------------------------------------------------------------
@pytest.mark.parametrize("name", theme.NAMES)
def test_no_empty_or_unreadable_button_on_any_page(app, tmp_path, name):
    w = _window(tmp_path, name)
    try:
        assert w.open_example(), w.messages
        problems = []
        for i in range(len(SECTIONS)):
            w.go_to(i)
            app.processEvents()
            _fresh()
            for b in w.findChildren(QPushButton) + w.findChildren(QToolButton):
                if not _on_screen(w, b):
                    continue
                label = b.text().strip() or b.toolTip()
                if not b.text().strip():
                    if b.icon().isNull() or not b.toolTip():
                        problems.append((SECTIONS[i], "no text and no icon+tooltip", b.objectName()))
                    continue
                ok, detail = readable(b, QPalette.ButtonText, 4.5 if b.isEnabled() else 3.0, margin=3)
                if not ok:
                    problems.append((SECTIONS[i], label, detail))
        assert not problems
    finally:
        _close(w)


@pytest.mark.parametrize("name", theme.NAMES)
def test_form_fields_have_visible_labels_and_labels_are_readable(app, tmp_path, name):
    w = _window(tmp_path, name)
    try:
        assert w.open_example(), w.messages
        problems, forms = [], 0
        for i in range(len(SECTIONS)):
            w.go_to(i)
            app.processEvents()
            _fresh()
            page = w.pages[i]
            for form in page.findChildren(QFormLayout):
                forms += 1
                for r in range(form.rowCount()):
                    field = form.itemAt(r, QFormLayout.FieldRole)
                    lab = form.itemAt(r, QFormLayout.LabelRole)
                    if field is None or field.widget() is None or not field.widget().isVisibleTo(w):
                        continue
                    if isinstance(field.widget(), (QLabel, QCheckBox)) and field.widget().text().strip():
                        continue  # a check box or a note carries its own text
                    if lab is None or not isinstance(lab.widget(), QLabel) or not lab.widget().text().strip():
                        problems.append((SECTIONS[i], "field without label", field.widget().objectName()))
            for lab in page.findChildren(QLabel):
                if lab.isVisibleTo(w) and lab.text().strip() and lab.width() > 4 and lab.height() > 4:
                    ok, detail = readable(lab, lab.foregroundRole(), 4.5 if lab.isEnabled() else 3.0)
                    if not ok:
                        problems.append((SECTIONS[i], lab.text()[:40], type(lab.parent()).__name__, detail))
        assert forms >= 3 and not problems
        pp = w.pages[6]
        labels = {pp.findChild(QFormLayout).labelForField(x).text() for x in (pp.name_edit, pp.notes_edit)}
        assert labels == {"Proje adı", "Açıklama"}
    finally:
        _close(w)


@pytest.mark.parametrize("name", theme.NAMES)
def test_inputs_use_the_theme_input_colour(app, tmp_path, name):
    """Inputs in the input colour (no white boxes from the OS palette), the project tree in the
    side bar colour like VS Code's explorer."""
    w = _window(tmp_path, name)
    try:
        w.go_to(6)
        app.processEvents()
        _fresh()
        page = w.pages[6]
        for widget, token in ((page.name_edit, "input"), (page.notes_edit, "input"), (w.tree, "sidebar")):
            assert isinstance(widget, (QLineEdit, QPlainTextEdit, QListWidget, QTreeWidget))
            _, bg, _ = rendered_contrast(widget, margin=3)
            assert bg == theme.tokens(name)[token], (type(widget).__name__, bg)
    finally:
        _close(w)


@pytest.mark.parametrize("name", theme.NAMES)
def test_dark_os_palette_does_not_change_the_look(app, tmp_path, name):
    """Simulate start-up under Windows dark mode (the platform palette is dark before the app
    applies its theme): the window must render pixel-identical to a light-OS start."""
    shots = []
    hints = app.styleHints()
    for os_palette, scheme in ((QPalette(), Qt.ColorScheme.Light), (_dark_os_palette(), Qt.ColorScheme.Dark)):
        if hasattr(hints, "setColorScheme"):
            hints.setColorScheme(scheme)
        app.setPalette(os_palette)
        theme.apply(app, name)
        w = _window(tmp_path, name)
        try:
            w.project.name = "test"
            w.project.notes = "leaching"
            w.refresh_all()
            w.go_to(0)
            app.processEvents()
            _fresh()
            shots.append(_pixels(w))
            # the 1.1 symptom: the action buttons' labels had the button's own colour
            for b in w.pages[0].findChildren(QPushButton):
                if b.isVisibleTo(w):
                    ok, detail = readable(b, QPalette.ButtonText, 4.5, margin=3)
                    assert ok, (b.text(), detail)
        finally:
            _close(w)
    if hasattr(hints, "unsetColorScheme"):
        hints.unsetColorScheme()
    theme.apply(app, theme.DEFAULT)
    assert shots[0].shape == shots[1].shape
    assert np.array_equal(shots[0], shots[1])


def test_stored_theme_names_open_the_one_theme_and_there_is_no_theme_menu(app, tmp_path):
    """Settings written by 1.2-1.6 may hold classic, light or dark: the window starts in the one
    theme, its charts carry it, and the Görünüm menu lists only the windows (no Tema submenu)."""
    from PySide6.QtWidgets import QMenu

    from doe_gui import charts
    from doe_gui.pages.analysis_page import AnalysisPage

    for stored in ("classic", "light", "dark"):
        w = _window(tmp_path, stored)
        try:
            assert w.theme_name == "dark" and theme.current() == "dark" and app.property("doe_theme") == "dark"
            assert app.palette().color(QPalette.Window).name() == theme.tokens()["bg"]
            view = [m for m in w.menuBar().findChildren(QMenu) if m.title().replace("&", "") == "Görünüm"]
            assert view
            assert [a.text().replace("&", "") for a in view[0].actions()] == SECTIONS
            assert not any(a.menu() for a in view[0].actions())
            if stored == "classic":
                assert w.open_example(), w.messages
                w.page(AnalysisPage).run_fit()
                assert w.tasks.wait(300)
                canvases = w.findChildren(charts.ChartCanvas)
                assert canvases
                for c in canvases:
                    assert c.figure.doe_theme == "dark"
                    assert QColor.fromRgbF(*c.figure.get_facecolor()).name() == theme.CHARTS["dark"]["bg"]
        finally:
            _close(w)


@pytest.mark.parametrize("name", theme.NAMES)
def test_toolbar_tree_and_status_bar(app, tmp_path, name):
    w = _window(tmp_path, name)
    try:
        app.processEvents()
        _fresh()
        buttons = [w.toolbar.widgetForAction(a) for a in w.toolbar.actions() if not a.isSeparator()]
        assert len(buttons) == 7
        for b in buttons:
            assert b.text().strip() and not b.icon().isNull()  # labelled: icon and text
            ok, detail = readable(b, QPalette.ButtonText, 4.5 if b.isEnabled() else 3.0, margin=2)
            assert ok, (b.text(), detail)
        for i in range(len(SECTIONS)):
            w.go_to(i)
            assert w.status_step.text() == f"Pencere: {SECTIONS[i]}"
        app.processEvents()
        _fresh()
        ratio, bg, _ = rendered_contrast(w.statusBar())
        assert bg == theme.tokens(name)["status"] and ratio >= 4.5
        ratio, bg, _ = rendered_contrast(w.tree, margin=2)
        assert bg == theme.tokens(name)["sidebar"] and ratio >= 4.5
        w.project.name = "<b>x</b>"
        w.mark_dirty(invalidate=False)
        assert w.status_project.textFormat() == Qt.PlainText
        assert w.status_project.text().startswith("<b>x</b>")
    finally:
        _close(w)


@pytest.mark.parametrize("name", theme.NAMES)
def test_spin_and_combo_arrows_are_visible(app, name):
    """Fusion's spin arrows vanished on dark buttons (empty-looking buttons): the theme style
    draws them in the text colour."""
    from PySide6.QtWidgets import QComboBox, QSpinBox, QStyle, QStyleOptionComboBox, QStyleOptionSpinBox

    theme.apply(app, name)
    try:
        spin = QSpinBox()
        spin.setRange(0, 10)
        spin.setValue(5)
        combo = QComboBox()
        combo.addItems(["Kuadratik", "Doğrusal"])
        for w in (spin, combo):
            w.resize(160, 28)
            w.show()
        app.processEvents()
        style = spin.style()
        opt = QStyleOptionSpinBox()
        spin.initStyleOption(opt)
        copt = QStyleOptionComboBox()
        combo.initStyleOption(copt)
        rects = [(spin, style.subControlRect(QStyle.CC_SpinBox, opt, QStyle.SC_SpinBoxUp, spin)),
                 (spin, style.subControlRect(QStyle.CC_SpinBox, opt, QStyle.SC_SpinBoxDown, spin)),
                 (combo, style.subControlRect(QStyle.CC_ComboBox, copt, QStyle.SC_ComboBoxArrow, combo))]
        for w, r in rects:
            arr = _image(w)[r.top():r.bottom() + 1, r.left():r.right() + 1]
            values, counts = np.unique(arr, return_counts=True)
            bg = _hex(values[np.argmax(counts)])
            best = max(theme.contrast_ratio(_hex(v), bg) for v, n in zip(values, counts) if n >= 2)
            assert best >= 3.0, (type(w).__name__, r, bg, best)
        for w in (spin, combo):
            w.close()
            w.deleteLater()
        _flush_deleted()
    finally:
        theme.apply(app, theme.DEFAULT)


@pytest.mark.parametrize("name", theme.NAMES)
def test_wizard_steps_are_readable_in_every_theme(app, tmp_path, name):
    """Every button, tile and label of the 5 wizard steps is readable; the chevron of the
    current step is drawn in its token colour."""
    w = _window(tmp_path, name)
    wiz = None
    try:
        assert w.open_example(), w.messages
        wiz = w.open_wizard()
        wiz.resize(1280, 780)
        problems = []
        for step in range(5):
            wiz.go_step(step)
            assert w.tasks.wait(60)
            app.processEvents()
            _fresh()
            for b in wiz.findChildren(QPushButton) + wiz.findChildren(QToolButton):
                if not b.isVisibleTo(wiz):
                    continue
                if not b.text().strip():
                    if b.icon().isNull() or not b.toolTip():
                        problems.append((step, "no text and no icon+tooltip", b.objectName()))
                    continue
                ok, detail = readable(b, QPalette.ButtonText, 4.5 if b.isEnabled() else 3.0, margin=3)
                if not ok:
                    problems.append((step, b.text(), detail))
            for lab in wiz.findChildren(QLabel):
                if lab.isVisibleTo(wiz) and lab.text().strip() and lab.width() > 4 and lab.height() > 4:
                    ok, detail = readable(lab, lab.foregroundRole(), 4.5 if lab.isEnabled() else 3.0)
                    if not ok:
                        problems.append((step, lab.text()[:40], detail))
            bar = _pixels(wiz.bar)
            seg = bar.shape[1] // 5
            # a pixel left of the label in the current segment: the step colour
            x = int(seg * step + (seg * 0.18 if step else seg * 0.06))
            assert _hex(bar[bar.shape[0] // 2, x]) == theme.tokens(name)["step_current"], step
        assert not problems, problems
    finally:
        if wiz is not None:
            wiz.close()
        _close(w)


def _inked(icon, size=24) -> set:
    img = icon.pixmap(size, size).toImage().convertToFormat(QImage.Format_ARGB32)
    return {img.pixelColor(x, y).name() for x in range(img.width()) for y in range(img.height())
            if img.pixelColor(x, y).alpha() == 255}


def test_every_page_shows_its_accent(app, tmp_path):
    """2.0: each page type has its own accent: the bar beside its title (rendered), the top
    line of its document tab, its tree and tab icon; the primary button is a gradient."""
    from PySide6.QtWidgets import QTabBar

    from doe_gui.mainwindow import PAGE_ICONS

    w = _window(tmp_path, theme.DEFAULT)
    try:
        assert w.open_example(), w.messages
        assert len(set(theme.PAGE_ACCENT[k] for k in PAGE_ICONS[1:])) == 6   # six pages, six hues
        root = w.tree.topLevelItem(0)
        for i in range(1, len(SECTIONS)):
            w.go_to(i)
            app.processEvents()
            _fresh()
            colour = theme.page_accent(PAGE_ICONS[i])
            head = w.pages[i].findChild(QLabel, "pageTitle")
            assert head.property("accent") == theme.PAGE_ACCENT[PAGE_ICONS[i]]
            px = _pixels(head)
            assert _hex(px[px.shape[0] // 2, 1]) == colour, SECTIONS[i]      # the title bar, as drawn
            assert colour in w.mdi.findChild(QTabBar).styleSheet()
            assert _inked(w.subwindows[i].windowIcon()) == {colour}
            assert _inked(root.child(i - 1).icon(0)) == {colour}
        qss = theme.stylesheet(theme.DEFAULT)
        t = theme.tokens()
        assert f"stop: 0 {t['primary']}, stop: 1 {t['primary_end']}" in qss
    finally:
        _close(w)
