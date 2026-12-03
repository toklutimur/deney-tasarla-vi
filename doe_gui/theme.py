"""The colour theme: palette, stylesheet, chart and report colours.

One theme: a dark base (menu bar, toolbar, project tree and status bar a step darker than the
surface the documents sit on, 1 px borders, flat controls with 2-4 px radii) with vivid accents
(2.0). Six accent hues are tokens (``violet``, ``cyan``, ``orange``, ``green``, ``pink``,
``yellow``); every page type has its own (``PAGE_ACCENT``: factors cyan, responses orange,
worksheet green, analysis violet, optimisation pink, notes yellow), shown as the top line of its
document tab, the bar beside its page title and the colour of its icon (``icon_color``). Focus
rings, the active tab line and selections use the violet accent; primary buttons are a
violet -> cyan gradient (``primary`` -> ``primary_end``; both ends are checked against the white
label, and since relative luminance is convex along a straight sRGB line, no colour in between is
lighter than the lighter end). Charts use a vivid categorical palette (``CHARTS[...]["series"]``)
and the perceptual ``plasma`` map for contours. Older theme names (``classic``, ``light``) resolve
to the one theme (``normalize``).

Self-contained on purpose: ``apply`` forces the Fusion style, sets a complete QPalette and a
stylesheet that gives every widget class in use explicit foreground AND background colours.
Nothing is left to the operating system's palette: in 1.1 the stylesheet painted buttons and
group boxes white but took the text colour from the OS palette, so under Windows dark mode
the labels were white on white and the inputs black (the OS ``Base`` colour).

Every colour in the GUI is a token of this module: the stylesheet, the icons (``icon``), the
charts (``CHARTS``) and the printed report (``REPORT``). ``tests/test_gui_theme.py`` checks that
the stylesheet uses only tokens and that no other ``doe_gui`` module writes a colour literal; the
readable pairs are listed in ``contrast_pairs`` (WCAG 2.x contrast ratio, >= 4.5 for text, >= 3
for disabled text, icons and other graphical marks).
"""

from __future__ import annotations

DEFAULT = "dark"
NAMES = (DEFAULT,)   # the one theme; 1.2-1.6 settings may still hold "classic" or "light"
UI_FONTS = ("Segoe UI", "DejaVu Sans")  # VS Code on Windows uses Segoe UI; DejaVu ships with matplotlib
MONO_FONTS = ("Cascadia Mono", "Consolas", "DejaVu Sans Mono")
# type scale (pt): body text, small notes, section headings, page titles
FONT_PT = {"body": 10, "small": 9.5, "heading": 12, "title": 14}

# token -> colour. Names describe the role, not the hue.
THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#1f1f1f",             # editor surface: the document windows
        "fg": "#cccccc",
        "fg_strong": "#e7e7e7",      # titles
        "muted": "#9d9d9d",          # hints, secondary text, inactive tabs
        "card": "#222222",           # group boxes, panels (a step above the surface)
        "border": "#2b2b2b",
        "sidebar": "#181818",        # menu bar, project tree, inactive document tabs
        "sidebar_fg": "#cccccc",
        # vivid accents (2.0): page colours, icons, chart series
        "violet": "#a78bfa",
        "cyan": "#22d3ee",
        "orange": "#fb923c",
        "green": "#4ade80",
        "pink": "#f472b6",
        "yellow": "#facc15",
        "accent": "#a78bfa",         # focus border, tab line, selected tile edge (the violet accent)
        "view": "#1f1f1f",           # tables, lists, text views
        "input": "#313131",          # line edits, spin boxes, combo boxes
        "input_border": "#3c3c3c",
        "placeholder": "#a0a0a0",
        "button": "#313131",         # secondary buttons
        "button_fg": "#cccccc",
        "button_hover": "#3c3c3c",
        "button_pressed": "#2a2a2a",
        "button_border": "#3c3c3c",
        "primary": "#7c3aed",        # primary buttons (gradient start), check marks, current wizard step
        "primary_end": "#0e7490",    # primary buttons: gradient end (violet -> cyan)
        "primary_fg": "#ffffff",
        "primary_hover": "#6d28d9",
        "primary_hover_end": "#155e75",
        "primary_pressed": "#5b21b6",
        "primary_pressed_end": "#164e63",
        "disabled": "#262626",
        "disabled_fg": "#808080",
        "selection": "#3b2a6b",
        "selection_fg": "#ffffff",
        "hover": "#2a2d2e",
        "header": "#252526",         # table headers
        "header_fg": "#cccccc",
        "grid": "#2b2b2b",
        "alt_row": "#242424",
        "tooltip": "#202020",
        "tooltip_fg": "#cccccc",
        "status": "#181818",
        "status_fg": "#cccccc",
        "status_hover": "#2b2b2b",   # progress bar groove in the status bar
        "menu": "#1f1f1f",
        "menu_fg": "#cccccc",
        "menu_sel": "#6d28d9",
        "menu_sel_fg": "#ffffff",
        "error": "#f85149",
        "warning_fg": "#cca700",
        "link": "#22d3ee",
        "big_value": "#a78bfa",
        "help_bg": "#252526",        # page-help panel
        "help_fg": "#cccccc",
        "help_border": "#3c3c3c",
        "next_bg": "#251d3a",        # next-step strip
        "next_fg": "#e7e7e7",
        "response_bg": "#3b2a16",    # worksheet columns to fill in (an orange tint, the responses' hue)
        "bad_bg": "#5a1d1d",         # optimizer cells that are not numbers
        "scroll": "#424242",
        "scroll_hover": "#4f4f4f",
        "mdi": "#181818",            # behind the document windows
        "toolbar": "#181818",
        "toolbar_fg": "#cccccc",
        "icon": "#cccccc",           # line icons without a colour of their own (``ICON_ACCENT``)
        "factor_head": "#0e3a44",    # worksheet/grid headers of factors (cyan tint, the factors' hue)
        "factor_head_fg": "#e7e7e7",
        "response_head": "#4a2810",  # ... and of responses (orange tint)
        "response_head_fg": "#e7e7e7",
        "excluded": "#3a3a3a",       # worksheet rows marked Hariç (>= 1.3:1 against the rows)
        "excluded_fg": "#c8c8c8",
        "derived": "#233424",        # worksheet cells computed by a formula (read-only)
        "derived_fg": "#cfe3c8",
        "step_current": "#7c3aed",   # wizard chevrons: current / done or reachable / not yet
        "step_current_fg": "#ffffff",
        "step_done": "#3c3c3c",
        "step_done_fg": "#e7e7e7",
        "step_todo": "#252526",
        "step_todo_fg": "#9d9d9d",
        "tile": "#252526",           # objective and start tiles: flat cards
        "tile_fg": "#cccccc",
        "tile_border": "#3c3c3c",
        "tile_hover": "#2a2d2e",
        "tile_sel": "#3b2a6b",
        "tile_sel_fg": "#ffffff",
    },
}

ACCENTS = ("violet", "cyan", "orange", "green", "pink", "yellow")
# the accent of each page type (keys: mainwindow.PAGE_ICONS)
PAGE_ACCENT = {"start": "violet", "factors": "cyan", "responses": "orange", "worksheet": "green",
               "analysis": "violet", "optimize": "pink", "notes": "yellow"}
# icon name -> accent; an icon not listed is drawn in the neutral "icon" token
ICON_ACCENT = {**PAGE_ACCENT, "wizard": "violet", "open": "yellow", "save": "cyan", "report": "orange",
               "example": "green", "screening": "cyan", "characterization": "orange", "rsm": "violet",
               "robustness": "green"}


def icon_color(name: str, theme_name: str | None = None) -> str:
    """The colour of the line icon ``name``: its accent, or the neutral ``icon`` token."""
    return color(ICON_ACCENT.get(name, "icon"), theme_name)


def page_accent(icon_name: str, theme_name: str | None = None) -> str:
    """The accent colour of a page type (``mainwindow.PAGE_ICONS`` key)."""
    return color(PAGE_ACCENT.get(icon_name, "accent"), theme_name)


def tab_accent_qss(icon_name: str, theme_name: str | None = None) -> str:
    """Style sheet for the document tab bar while page ``icon_name`` is active: its top line in
    the page's accent (Qt style sheets cannot address one tab, so the bar gets the rule)."""
    return "QTabBar::tab:selected { border-top: 2px solid %s; }" % page_accent(icon_name, theme_name)


# matplotlib colours: "dark" on screen, "print" for the report's charts (a printed page is white).
# Series (point, ref, sof, star) reach 3:1 against the chart background and differ from each other
# (tests/test_gui_theme.py). infeasible*: the hatched wash over the part of a contour / sweet-spot
# plot outside the constraints (fill with alpha, hatch and edge line opaque; the edge reaches 3:1
# against the background and the fill, as for a graphical object). marker_edge rings the optimum
# star, contour_line draws the iso-lines over the contour map (``cmap``: plasma, perceptual and colourful; its
# dark end needs light lines). ``series`` is the categorical palette, in the accent hues.
CHARTS: dict[str, dict] = {
    "dark": {"bg": "#1f1f1f", "fg": "#cccccc", "muted": "#9d9d9d", "grid": "#333333", "axis": "#6e6e6e",
             "point": "#22d3ee", "ref": "#fb923c", "insignificant": "#6e7681",
             "sof": {"R2": "#4ade80", "Q2": "#22d3ee", "validity": "#facc15", "repro": "#a78bfa"},
             "series": ("#a78bfa", "#22d3ee", "#fb923c", "#4ade80", "#f472b6", "#facc15"),
             "sweet": ("#831843", "#5b21b6", "#15803d"), "edge": "#cccccc", "star": "#f472b6",
             "marker_edge": "#ffffff", "contour_line": "#ffffff", "cmap": "plasma",
             "infeasible": "#0a0a0a", "infeasible_alpha": 0.7, "infeasible_edge": "#d4d4d4"},
    "print": {"bg": "#ffffff", "fg": "#1f1f1f", "muted": "#616161", "grid": "#e5e5e5", "axis": "#6e6e6e",
              "point": "#0e7490", "ref": "#c2410c", "insignificant": "#a0aab4",
              "sof": {"R2": "#15803d", "Q2": "#0e7490", "validity": "#b45309", "repro": "#7c3aed"},
              "series": ("#7c3aed", "#0e7490", "#c2410c", "#15803d", "#be185d", "#a16207"),
              "sweet": ("#fbcfe8", "#ddd6fe", "#4ade80"), "edge": "#616161", "star": "#db2777",
              "marker_edge": "#ffffff", "contour_line": "#ffffff", "cmap": "plasma",
              "infeasible": "#9e9e9e", "infeasible_alpha": 0.75, "infeasible_edge": "#212121"},
}

# The printed report (HTML / PDF): white paper, headings in a dark violet of the accent family. Text pairs are in
# ``report_pairs`` (checked like the UI pairs).
REPORT: dict[str, str] = {
    "text": "#1f1f1f", "title": "#6d28d9", "heading": "#6d28d9", "heading_rule": "#ddd6fe",
    "page": "#ffffff", "th_bg": "#f3f3f3", "cell_border": "#d4d4d4", "note": "#616161",
    "warn": "#b5200d", "good": "#1a7f37", "bad": "#b5200d", "mark": "#000000",
}


def report_pairs() -> list[tuple[str, str, str, float]]:
    """(what, foreground key, background key, minimum ratio) of the printed report."""
    return [("report text", "text", "page", 4.5), ("report title", "title", "page", 4.5),
            ("report headings", "heading", "page", 4.5), ("table headers", "text", "th_bg", 4.5),
            ("notes", "note", "page", 4.5), ("warnings", "warn", "page", 4.5),
            ("good values", "good", "page", 4.5), ("bad values", "bad", "page", 4.5),
            ("page header and numbers", "mark", "page", 4.5)]


def report_css() -> str:
    r = REPORT
    return f"""
body {{ font-family: 'Segoe UI', 'DejaVu Sans', Arial, sans-serif; font-size: 9pt; color: {r['text']}; }}
h1 {{ font-size: 17pt; font-weight: 600; color: {r['title']}; margin-bottom: 2px; }}
h2 {{ font-size: 13pt; font-weight: 600; color: {r['heading']}; margin-top: 16px;
      border-bottom: 1px solid {r['heading_rule']}; }}
h3 {{ font-size: 10.5pt; font-weight: 600; color: {r['text']}; margin-top: 10px; }}
table.t {{ border-collapse: collapse; margin: 4px 0 8px 0; }}
table.t th {{ background-color: {r['th_bg']}; font-weight: 600; text-align: left; }}
table.t th, table.t td {{ border: 1px solid {r['cell_border']}; padding: 2px 5px; }}
td.n {{ text-align: right; white-space: nowrap; }}
table.s8 th, table.s8 td {{ font-size: 8pt; }}
table.s7 th, table.s7 td {{ font-size: 7pt; padding: 1px 2px; }}
p.note {{ color: {r['note']}; }}
p.warn {{ color: {r['warn']}; }}
.good {{ color: {r['good']}; font-weight: 600; }}
.bad {{ color: {r['bad']}; font-weight: 600; }}
img {{ max-width: 100%; }}
"""


_current = DEFAULT


def normalize(name: str | None = None) -> str:
    """The theme any ``name`` stands for: always the one theme (``classic``, ``light`` and
    unknown names from older settings included)."""
    return DEFAULT


def current() -> str:
    return _current


def tokens(name: str | None = None) -> dict[str, str]:
    return THEMES[normalize(name) if name else _current]


def color(token: str, name: str | None = None) -> str:
    return tokens(name)[token]


def chart_style(name: str | None = None) -> dict:
    """Chart colours: ``"print"`` for the report, the screen theme for anything else."""
    return CHARTS["print"] if name == "print" else CHARTS[normalize(name) if name else _current]


# --- contrast (WCAG 2.x) --------------------------------------------------------------
def _channel(c: int) -> float:
    s = c / 255.0
    return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4


def relative_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast_ratio(a: str, b: str) -> float:
    la, lb = sorted((relative_luminance(a), relative_luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def contrast_pairs(name: str) -> list[tuple[str, str, str, float]]:
    """(what, foreground token, background token, minimum ratio) for every text/background
    combination the stylesheet produces."""
    text = 4.5
    pairs = [
        ("body text", "fg", "bg"), ("titles", "fg_strong", "bg"), ("hints", "muted", "bg"),
        ("text in group boxes", "fg", "card"), ("hints in group boxes", "muted", "card"),
        ("group box titles", "fg_strong", "card"),
        ("side bar", "sidebar_fg", "sidebar"), ("side bar title", "muted", "sidebar"),
        ("side bar hover", "sidebar_fg", "hover"), ("side bar selection", "selection_fg", "selection"),
        ("project tree", "fg", "sidebar"), ("tree title", "fg_strong", "sidebar"),
        ("inputs", "fg", "input"), ("placeholders", "placeholder", "input"),
        ("buttons", "button_fg", "button"), ("buttons, hover", "button_fg", "button_hover"),
        ("buttons, pressed", "button_fg", "button_pressed"),
        ("primary buttons", "primary_fg", "primary"), ("primary buttons, hover", "primary_fg", "primary_hover"),
        ("primary buttons, pressed", "primary_fg", "primary_pressed"),
        # the gradient's other end (no colour in between is lighter than the lighter end)
        ("primary buttons, gradient end", "primary_fg", "primary_end"),
        ("primary buttons, hover, gradient end", "primary_fg", "primary_hover_end"),
        ("primary buttons, pressed, gradient end", "primary_fg", "primary_pressed_end"),
        ("table selection", "selection_fg", "selection"), ("table rows", "fg", "view"),
        ("placeholders in grids", "placeholder", "view"), ("hints in lists", "muted", "view"),
        ("alternate table rows", "fg", "alt_row"), ("table headers", "header_fg", "header"),
        ("list hover", "fg", "hover"),
        ("tooltips", "tooltip_fg", "tooltip"), ("status bar", "status_fg", "status"),
        ("status bar hover", "status_fg", "status_hover"),
        ("menus", "menu_fg", "menu"), ("menu bar", "menu_fg", "sidebar"), ("menu bar hover", "menu_fg", "hover"),
        ("menu selection", "menu_sel_fg", "menu_sel"),
        ("errors", "error", "bg"), ("errors in group boxes", "error", "card"),
        ("disabled-reason text", "warning_fg", "bg"), ("disabled-reason text in group boxes", "warning_fg", "card"),
        ("links", "link", "bg"), ("big values", "big_value", "card"), ("big values on page", "big_value", "bg"),
        ("page help", "help_fg", "help_bg"), ("next-step strip", "next_fg", "next_bg"),
        ("worksheet columns to fill", "fg", "response_bg"), ("invalid optimizer cells", "fg", "bad_bg"),
        ("tabs", "fg_strong", "bg"), ("inactive tabs", "muted", "bg"), ("inactive tabs, hover", "fg", "hover"),
        ("tabs in group boxes", "fg_strong", "card"), ("inactive tabs in group boxes", "muted", "card"),
        ("inactive document tabs", "muted", "sidebar"),
        ("checked help button", "primary_fg", "primary"), ("help button", "link", "bg"),
        ("toolbar", "toolbar_fg", "toolbar"), ("toolbar hover", "toolbar_fg", "hover"),
        ("toolbar pressed", "toolbar_fg", "button_pressed"),
        ("factor column headers", "factor_head_fg", "factor_head"),
        ("response column headers", "response_head_fg", "response_head"),
        ("excluded worksheet rows", "excluded_fg", "excluded"),
        ("derived (formula) worksheet cells", "derived_fg", "derived"),
        ("current wizard step", "step_current_fg", "step_current"), ("done wizard step", "step_done_fg", "step_done"),
        ("wizard step not yet reachable", "step_todo_fg", "step_todo"),
        ("tiles", "tile_fg", "tile"), ("tiles, hover", "tile_fg", "tile_hover"),
        ("selected tile", "tile_sel_fg", "tile_sel"),
        ("text in panels", "fg", "card"), ("titles in panels", "fg_strong", "card"),
        ("hints in panels", "muted", "card"),
        ("selected document tab", "fg_strong", "bg"),
    ]
    out = [(what, fg, bg, text) for what, fg, bg in pairs]
    out += [("disabled buttons", "disabled_fg", "disabled", 3.0),
            ("disabled inputs", "disabled_fg", "input", 3.0),
            ("disabled tiles", "disabled_fg", "disabled", 3.0),
            # not text: the grey of a Hariç row must stand out from the normal rows
            ("excluded row tint against normal rows", "excluded", "view", 1.3),
            # a formula cell must look different from a cell to type into
            ("derived cell tint against normal rows", "derived", "view", 1.1),
            ("accent marks on panels (tab line, tile frame)", "accent", "card", 3.0),
            ("accent marks on the page (tab underline)", "accent", "bg", 3.0),
            ("selected tile frame (with a 3 px left edge)", "accent", "tile_sel", 1.5),
            ("toolbar icons", "icon", "toolbar", 3.0), ("tree icons", "icon", "sidebar", 3.0),
            ("icons on the page", "icon", "bg", 3.0), ("icons on tiles", "icon", "tile", 3.0),
            ("icons on hovered tiles", "icon", "tile_hover", 3.0),
            ("icons on the selected tile", "tile_sel_fg", "tile_sel", 3.0),
            ("disabled icons", "disabled_fg", "bg", 3.0),
            ("focus border", "accent", "input", 3.0),
            ("check box frame", "muted", "input", 3.0), ("check box frame in group boxes", "muted", "card", 3.0),
            ("check mark", "primary_fg", "primary", 4.5), ("arrows", "fg", "input", 4.5)]
    # every accent is an icon colour and a page mark (tab line, title bar, list edge): 3:1 on each
    # surface it is drawn on (WCAG 1.4.11, graphical objects)
    for a in ACCENTS:
        for bg in ("bg", "card", "sidebar", "toolbar", "tile", "tile_hover", "hover"):
            out.append((f"{a} accent on {bg}", a, bg, 3.0))
    return out


# --- palette and stylesheet -----------------------------------------------------------
def palette(name: str):
    from PySide6.QtGui import QColor, QPalette

    t = THEMES[normalize(name)]
    p = QPalette()
    c = {k: QColor(v) for k, v in t.items()}
    roles = {
        QPalette.Window: c["bg"], QPalette.WindowText: c["fg"], QPalette.Base: c["input"],
        QPalette.AlternateBase: c["alt_row"], QPalette.ToolTipBase: c["tooltip"],
        QPalette.ToolTipText: c["tooltip_fg"], QPalette.PlaceholderText: c["placeholder"],
        QPalette.Text: c["fg"], QPalette.Button: c["button"], QPalette.ButtonText: c["button_fg"],
        QPalette.BrightText: c["error"], QPalette.Highlight: c["selection"],
        QPalette.HighlightedText: c["selection_fg"], QPalette.Link: c["link"], QPalette.LinkVisited: c["link"],
        QPalette.Light: c["button_hover"], QPalette.Midlight: c["button_hover"], QPalette.Mid: c["border"],
        QPalette.Dark: c["button_pressed"], QPalette.Shadow: c["sidebar"], QPalette.Accent: c["accent"],
    }
    for role, col in roles.items():
        p.setColor(QPalette.All, role, col)
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText, QPalette.HighlightedText):
        p.setColor(QPalette.Disabled, role, c["disabled_fg"])
    p.setColor(QPalette.Disabled, QPalette.Button, c["disabled"])
    return p


def stylesheet(name: str) -> str:
    t = dict(THEMES[normalize(name)])
    t["ui"] = ", ".join(f'"{f}"' for f in UI_FONTS)
    t["mono"] = ", ".join(f'"{f}"' for f in MONO_FONTS)
    t.update({f"pt_{k}": v for k, v in FONT_PT.items()})
    grad = "qlineargradient(x1: 0, y1: 0, x2: 1, y2: 0, stop: 0 %s, stop: 1 %s)"
    t["primary_grad"] = grad % (t["primary"], t["primary_end"])
    t["primary_hover_grad"] = grad % (t["primary_hover"], t["primary_hover_end"])
    t["primary_pressed_grad"] = grad % (t["primary_pressed"], t["primary_pressed_end"])
    # the bar beside a page title in the page's accent (BasePage sets the label's "accent")
    t["page_title_rules"] = "\n".join(
        '#pageTitle[accent="%s"] { border-left: 4px solid %s; padding-left: 8px; }' % (a, t[a]) for a in ACCENTS)
    return """
* { font-family: %(ui)s; font-size: %(pt_body)spt; }
QWidget { color: %(fg)s; background-color: %(bg)s; selection-background-color: %(selection)s;
          selection-color: %(selection_fg)s; }
QWidget:disabled { color: %(disabled_fg)s; }
QMainWindow, QDialog, QMessageBox, QStackedWidget { background-color: %(bg)s; }
QLabel { background: transparent; color: %(fg)s; }
QLabel:disabled { color: %(disabled_fg)s; }

/* toolbar, project tree, document area (VS Code: activity/side bar darker than the editor) */
QToolBar { background-color: %(toolbar)s; border: none; border-bottom: 1px solid %(border)s; spacing: 2px;
           padding: 2px 6px; }
QToolBar QToolButton { color: %(toolbar_fg)s; background-color: transparent; border: 1px solid transparent;
                       border-radius: 4px; padding: 3px 6px; }
QToolBar QToolButton:hover { background-color: %(hover)s; }
QToolBar QToolButton:pressed { background-color: %(button_pressed)s; }
QToolBar QToolButton:disabled { color: %(disabled_fg)s; }
QToolBar::separator { background-color: %(border)s; width: 1px; margin: 6px 6px; }
#projectTree { background-color: %(sidebar)s; color: %(fg)s; border: none; }
#treeTitle { color: %(fg_strong)s; background-color: %(sidebar)s; font-weight: 600; padding: 6px 10px;
             border-bottom: 1px solid %(border)s; }
#treePanel { background-color: %(sidebar)s; border-right: 1px solid %(border)s; }
QMdiArea QTabBar::tab { color: %(muted)s; background-color: %(sidebar)s; border: none;
                        border-right: 1px solid %(border)s; border-top: 2px solid %(sidebar)s; padding: 6px 14px; }
QMdiArea QTabBar::tab:selected { color: %(fg_strong)s; background-color: %(bg)s; border-top: 2px solid %(accent)s;
                                 border-bottom: none; }
#projectTree::item:selected { border-left: 3px solid %(accent)s; }
QMdiArea QTabBar::tab:hover:!selected { color: %(fg)s; background-color: %(hover)s; }

/* start screen and wizard: flat cards */
#startTitle { font-size: %(pt_title)spt; font-weight: 600; color: %(fg_strong)s; }
QToolButton#tile, QToolButton#startTile { color: %(tile_fg)s; background-color: %(tile)s;
                                          border: 1px solid %(tile_border)s; border-radius: 4px;
                                          font-weight: 600; padding: 8px 6px; }
QToolButton#startTile { padding: 10px 8px; }
QToolButton#tile:hover, QToolButton#startTile:hover { background-color: %(tile_hover)s; border-color: %(accent)s; }
QToolButton#tile[selected="true"], QToolButton#tile[selected="true"]:hover {
    color: %(tile_sel_fg)s; background-color: %(tile_sel)s; border: 1px solid %(accent)s;
    border-left: 3px solid %(accent)s; }
QToolButton#startTile:disabled { color: %(disabled_fg)s; background-color: %(disabled)s; border-color: %(border)s; }
#wizardPanel { background-color: %(card)s; border: 1px solid %(border)s; border-radius: 4px; }
#wizardPanel QLabel { background: transparent; }
#wizardInfo { background-color: %(card)s; border: none; border-top: 1px solid %(border)s; }
#stepTitle { font-size: %(pt_heading)spt; font-weight: 600; color: %(fg_strong)s; }
#countLabel { color: %(muted)s; }

/* page header and texts */
#pageTitle { font-size: %(pt_title)spt; font-weight: 600; color: %(fg_strong)s; }
%(page_title_rules)s
#pageHint { color: %(muted)s; }
#errorText { color: %(error)s; }
#reasonText { color: %(warning_fg)s; font-size: %(pt_small)spt; }
#bigValue { font-size: %(pt_heading)spt; font-weight: 600; color: %(big_value)s; }
#helpText { color: %(fg)s; background-color: %(card)s; border: 1px solid %(border)s; border-radius: 4px;
            padding: 8px; }
#helpButton { font-weight: 700; color: %(link)s; background-color: %(bg)s; border: 1px solid %(link)s;
              border-radius: 12px; min-width: 24px; min-height: 24px; max-width: 24px; max-height: 24px; }
#helpButton:hover { background-color: %(hover)s; }
#helpButton:checked { background-color: %(primary)s; color: %(primary_fg)s; border-color: %(primary)s; }
#helpPanel { background-color: %(help_bg)s; border: 1px solid %(help_border)s; border-radius: 4px; }
#helpPanel QLabel, #helpPanel QToolButton { color: %(help_fg)s; background: transparent; }
#helpBrowser { background-color: %(help_bg)s; color: %(help_fg)s; border: none; }
#nextStep { background-color: %(next_bg)s; border: 1px solid %(border)s; border-left: 3px solid %(accent)s;
            border-radius: 4px; }
#nextStep QLabel { color: %(next_fg)s; background: transparent; }
#overview { color: %(fg)s; }

/* group boxes (cards) */
QGroupBox { font-weight: 600; color: %(fg_strong)s; background-color: %(card)s; border: 1px solid %(border)s;
            border-radius: 4px; margin-top: 14px; padding: 12px 8px 8px 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: %(fg_strong)s;
                   background-color: transparent; }
QGroupBox QWidget { background-color: %(card)s; }
QGroupBox QLabel { font-weight: 400; }
QGroupBox QLineEdit, QGroupBox QPlainTextEdit, QGroupBox QTextEdit, QGroupBox QComboBox, QGroupBox QSpinBox,
QGroupBox QDoubleSpinBox { background-color: %(input)s; font-weight: 400; }
QGroupBox QTextBrowser, QGroupBox QListWidget, QGroupBox QTableWidget { background-color: %(view)s;
    font-weight: 400; }
QGroupBox QPushButton { background-color: %(button)s; }
QGroupBox QPushButton#primary { background: %(primary_grad)s; }

/* buttons: flat, 1 px border, hover only lightens */
QPushButton { color: %(button_fg)s; background-color: %(button)s; border: 1px solid %(button_border)s;
              border-radius: 3px; padding: 5px 14px; min-height: 18px; }
QPushButton:hover { background-color: %(button_hover)s; }
QPushButton:pressed { background-color: %(button_pressed)s; }
QPushButton:focus { border: 1px solid %(accent)s; }
QPushButton:disabled { color: %(disabled_fg)s; background-color: %(disabled)s; border-color: %(border)s; }
QPushButton#primary, QPushButton#nextButton { color: %(primary_fg)s; background: %(primary_grad)s;
              border: 1px solid %(primary)s; font-weight: 600; padding: 6px 18px; }
QPushButton#primary:hover, QPushButton#nextButton:hover { background: %(primary_hover_grad)s;
              border-color: %(primary_hover)s; }
QPushButton#primary:pressed, QPushButton#nextButton:pressed { background: %(primary_pressed_grad)s; }
QPushButton#primary:focus, QPushButton#nextButton:focus { border: 1px solid %(fg_strong)s; }
QPushButton#primary:disabled { color: %(disabled_fg)s; background-color: %(disabled)s; border-color: %(border)s; }
QToolButton { color: %(button_fg)s; background-color: transparent; border: 1px solid transparent;
              border-radius: 3px; padding: 3px 6px; }
QToolButton:hover { background-color: %(button_hover)s; }
QToolButton:pressed, QToolButton:checked { background-color: %(button_pressed)s; }
QToolButton:disabled { color: %(disabled_fg)s; }

/* inputs */
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    color: %(fg)s; background-color: %(input)s; border: 1px solid %(input_border)s; border-radius: 2px;
    padding: 3px 6px; selection-background-color: %(selection)s; selection-color: %(selection_fg)s; }
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus,
QComboBox:focus { border: 1px solid %(accent)s; }
QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled,
QComboBox:disabled { color: %(disabled_fg)s; background-color: %(disabled)s; }
QComboBox { padding-right: 18px; }
QComboBox QAbstractItemView { color: %(fg)s; background-color: %(menu)s; border: 1px solid %(border)s;
                              selection-background-color: %(menu_sel)s; selection-color: %(menu_sel_fg)s;
                              outline: none; }
QCheckBox, QRadioButton { color: %(fg)s; background: transparent; spacing: 6px; }
QCheckBox:disabled, QRadioButton:disabled { color: %(disabled_fg)s; }
QTextBrowser { color: %(fg)s; background-color: %(view)s; border: 1px solid %(border)s; }

/* lists, tables, trees */
QListWidget, QListView, QTreeView, QTreeWidget { color: %(fg)s; background-color: %(view)s;
    border: 1px solid %(border)s; outline: none; alternate-background-color: %(alt_row)s; }
QListWidget::item:hover, QTreeView::item:hover { background-color: %(hover)s; }
QListWidget::item:selected, QTreeView::item:selected { background-color: %(selection)s;
    color: %(selection_fg)s; }
QTableView, QTableWidget { color: %(fg)s; background-color: %(view)s; border: 1px solid %(border)s;
    gridline-color: %(grid)s; alternate-background-color: %(alt_row)s;
    selection-background-color: %(selection)s; selection-color: %(selection_fg)s; }
QTableView QTableCornerButton::section { background-color: %(header)s; border: none;
    border-right: 1px solid %(border)s; border-bottom: 1px solid %(border)s; }
QHeaderView { background-color: %(header)s; }
QHeaderView::section { color: %(header_fg)s; background-color: %(header)s; border: none;
    border-right: 1px solid %(border)s; border-bottom: 1px solid %(border)s; padding: 4px 6px;
    font-weight: 600; }

/* tabs: flat, the active one underlined in the accent */
QTabWidget::pane { border: 1px solid %(border)s; background-color: %(bg)s; top: -1px; }
QTabWidget > QWidget, QTabWidget QStackedWidget > QWidget { background-color: %(bg)s; }
QTabBar { background: transparent; }
QTabBar::tab { color: %(muted)s; background-color: transparent; border: none;
               border-bottom: 2px solid transparent; padding: 6px 14px; margin-right: 2px; }
QTabBar::tab:selected { color: %(fg_strong)s; background-color: transparent; border-bottom: 2px solid %(accent)s; }
QTabBar::tab:hover:!selected { color: %(fg)s; background-color: %(hover)s; }

/* scroll bars (thin, VS Code-like) */
QScrollBar:vertical { background: transparent; width: 12px; margin: 0; border: none; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 0; border: none; }
QScrollBar::handle:vertical { background-color: %(scroll)s; min-height: 24px; border-radius: 0; margin: 0 2px; }
QScrollBar::handle:horizontal { background-color: %(scroll)s; min-width: 24px; border-radius: 0; margin: 2px 0; }
QScrollBar::handle:hover { background-color: %(scroll_hover)s; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; border: none; background: none; }
QScrollBar::add-page, QScrollBar::sub-page { background: none; }
QScrollArea { border: none; background-color: %(bg)s; }

/* menus, tooltips, status bar, misc */
QMenuBar { color: %(menu_fg)s; background-color: %(sidebar)s; border-bottom: 1px solid %(border)s; }
QMenuBar::item { background: transparent; padding: 4px 10px; border-radius: 4px; }
QMenuBar::item:selected { background-color: %(hover)s; color: %(menu_fg)s; }
QMenu { color: %(menu_fg)s; background-color: %(menu)s; border: 1px solid %(border)s; padding: 4px; }
QMenu::item { padding: 5px 28px 5px 24px; background: transparent; border-radius: 3px; }
QMenu::item:selected { background-color: %(menu_sel)s; color: %(menu_sel_fg)s; }
QMenu::item:disabled { color: %(disabled_fg)s; }
QMenu::separator { height: 1px; background-color: %(border)s; margin: 4px 8px; }
QToolTip { color: %(tooltip_fg)s; background-color: %(tooltip)s; border: 1px solid %(border)s; padding: 4px; }
QStatusBar { color: %(status_fg)s; background-color: %(status)s; border: none; border-top: 1px solid %(border)s; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: %(status_fg)s; background: transparent; padding: 0 8px; }
QStatusBar QProgressBar { background-color: %(status_hover)s; border: none; border-radius: 2px; max-height: 6px; }
QStatusBar QProgressBar::chunk { background: %(primary_grad)s; border-radius: 2px; }
QProgressBar { color: %(fg)s; background-color: %(input)s; border: 1px solid %(border)s; border-radius: 2px;
               text-align: center; }
QProgressBar::chunk { background: %(primary_grad)s; }
QSplitter { background-color: %(bg)s; }
QSplitter::handle { background-color: %(border)s; }
QSplitter::handle:hover { background-color: %(accent)s; }
QSplitter::handle:horizontal { width: 3px; }
QSplitter::handle:vertical { height: 3px; }
QDialogButtonBox QPushButton { min-width: 72px; }
""" % t


_STYLE = None


def _style():
    """Fusion with check boxes, radio buttons and arrows drawn in the theme's colours (Fusion
    derives them from the palette with low contrast on dark backgrounds; styling those
    sub-controls in QSS instead would need image files)."""
    global _STYLE
    if _STYLE is not None:
        return _STYLE
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
    from PySide6.QtWidgets import QProxyStyle, QStyle

    arrows = {QStyle.PE_IndicatorArrowDown: ((-1, -0.5), (0, 0.5), (1, -0.5)),
              QStyle.PE_IndicatorArrowUp: ((-1, 0.5), (0, -0.5), (1, 0.5)),
              QStyle.PE_IndicatorArrowLeft: ((0.5, -1), (-0.5, 0), (0.5, 1)),
              QStyle.PE_IndicatorArrowRight: ((-0.5, -1), (0.5, 0), (-0.5, 1))}
    # the stylesheet style asks for spin-box arrows with these (Fusion draws them in a colour
    # that vanishes on dark buttons, so the buttons looked empty)
    arrows[QStyle.PE_IndicatorSpinUp] = arrows[QStyle.PE_IndicatorSpinPlus] = arrows[QStyle.PE_IndicatorArrowUp]
    arrows[QStyle.PE_IndicatorSpinDown] = arrows[QStyle.PE_IndicatorSpinMinus] = arrows[QStyle.PE_IndicatorArrowDown]
    checks = (QStyle.PE_IndicatorCheckBox, QStyle.PE_IndicatorItemViewItemCheck)

    def chevron(painter, rect, element, enabled):
        t = THEMES[_current]
        r = QRectF(rect)
        half = max(3.0, min(4.5, min(r.width(), r.height()) / 3.5))
        c = r.center()
        pts = [QPointF(c.x() + dx * half, c.y() + dy * half) for dx, dy in arrows[element]]
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(t["fg"] if enabled else t["disabled_fg"]), 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawPolyline(QPolygonF(pts))
        painter.restore()

    class DoEStyle(QProxyStyle):
        def drawPrimitive(self, element, option, painter, widget=None):
            t = THEMES[_current]
            enabled = bool(option.state & QStyle.State_Enabled)
            if element in arrows:
                chevron(painter, option.rect, element, enabled)
                return
            if element in checks or element == QStyle.PE_IndicatorRadioButton:
                r = QRectF(option.rect)
                side = min(r.width(), r.height(), 16.0) - 1
                box = QRectF(r.center().x() - side / 2, r.center().y() - side / 2, side, side)
                on = bool(option.state & QStyle.State_On)
                partial = bool(option.state & QStyle.State_NoChange)
                fill = t["primary"] if (on or partial) and enabled else t["disabled"] if not enabled else t["input"]
                edge = t["primary"] if (on or partial) and enabled else t["disabled_fg"] if not enabled else t["muted"]
                painter.save()
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(QPen(QColor(edge), 1))
                painter.setBrush(QColor(fill))
                mark = QColor(t["primary_fg"] if enabled else t["disabled_fg"])
                if element == QStyle.PE_IndicatorRadioButton:
                    painter.drawEllipse(box)
                    if on:
                        painter.setPen(Qt.NoPen)
                        painter.setBrush(mark)
                        painter.drawEllipse(box.center(), side / 5, side / 5)
                else:
                    painter.drawRoundedRect(box, 3, 3)
                    pen = QPen(mark, 1.8)
                    pen.setCapStyle(Qt.RoundCap)
                    pen.setJoinStyle(Qt.RoundJoin)
                    painter.setPen(pen)
                    x, y, w = box.x(), box.y(), box.width()
                    if partial:
                        painter.drawLine(QPointF(x + w * 0.25, y + w * 0.5), QPointF(x + w * 0.75, y + w * 0.5))
                    elif on:
                        painter.drawPolyline(QPolygonF([QPointF(x + w * 0.22, y + w * 0.52),
                                                        QPointF(x + w * 0.42, y + w * 0.72),
                                                        QPointF(x + w * 0.78, y + w * 0.3)]))
                painter.restore()
                return
            super().drawPrimitive(element, option, painter, widget)

    _STYLE = DoEStyle("Fusion")
    return _STYLE


def apply(app, name: str | None = None) -> str:
    """Force Fusion, set the palette and the stylesheet on ``app``. Returns the name actually
    applied (every name resolves to the one theme, ``normalize``)."""
    from PySide6.QtGui import QFont

    global _current
    name = normalize(name)
    _current = name
    if app.style() is not _style():
        app.setStyle(_style())
    font = QFont()
    font.setFamilies(list(UI_FONTS))
    font.setPointSizeF(FONT_PT["body"])
    if app.font() != font:   # unchanged on a theme switch: no font-change walk over every widget
        app.setFont(font)
    app.setPalette(palette(name))
    app.setStyleSheet(stylesheet(name))
    app.setProperty("doe_theme", name)
    return name


def ensure(app, name: str | None) -> str:
    """Apply ``name`` unless it is already the applied theme of ``app`` (building a window must
    not re-polish the whole application when nothing changed)."""
    name = normalize(name)
    if app.property("doe_theme") == name and app.styleSheet():
        return name
    return apply(app, name)


def follow_os_changes(app) -> None:
    """When Windows switches between light and dark mode while the app runs, Qt hands out a new
    platform palette: put ours back so the look never depends on the OS setting."""
    hints = app.styleHints()
    if hasattr(hints, "colorSchemeChanged"):
        hints.colorSchemeChanged.connect(lambda *_: apply(app, _current))
