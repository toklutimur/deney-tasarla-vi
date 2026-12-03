"""Matplotlib charts (Qt canvas) for the analysis and optimisation pages.

Every chart draws engine output only: summary statistics, coefficients and
CIs from ``ResponseModel``, observed/predicted from ``FitResult``, the contour
grid from ``engine.contour_grid``. Fonts: DejaVu Sans (ships with
matplotlib, covers Turkish letters).

Colours follow the app theme (``theme.CHARTS``): each figure carries its theme name and
``_finish`` paints the background, axes, ticks, labels, titles and legends with it after the
chart function ran. The report always renders with the "print" style (white paper).
No global rcParams are switched per theme: the report is drawn in a worker thread while the
UI may be drawing too.
"""

from __future__ import annotations

import os
from contextlib import contextmanager

os.environ.setdefault("QT_API", "pyside6")

import matplotlib  # noqa: E402

matplotlib.use("QtAgg")
import numpy as np  # noqa: E402
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from doe_gui import theme  # noqa: E402
from doe_gui.texts import INFEASIBLE_LABEL  # noqa: E402
from doe_gui.engine import normal_quantiles  # noqa: E402

matplotlib.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 10, "axes.titleweight": "bold",
    "text.parse_math": False,  # names like 'a$b$' are labels, not TeX
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.linewidth": 0.6,
})


def _st(fig: Figure) -> dict:
    """Chart colours of the theme ``fig`` is drawn in."""
    return theme.chart_style(getattr(fig, "doe_theme", None))


def _finish(fig: Figure) -> None:
    """Paint everything matplotlib coloured by default with the figure's theme colours."""
    st = _st(fig)
    fig.set_facecolor(st["bg"])
    for ax in fig.axes:
        ax.set_facecolor(st["bg"])
        ax.title.set_color(st["fg"])
        ax.xaxis.label.set_color(st["fg"])
        ax.yaxis.label.set_color(st["fg"])
        ax.tick_params(colors=st["axis"], labelcolor=st["fg"], which="both", grid_color=st["grid"])
        for spine in ax.spines.values():
            spine.set_color(st["axis"])
        legend = ax.get_legend()
        if legend is not None:
            _style_legend(legend, st)
    for legend in fig.legends:
        _style_legend(legend, st)


def _style_legend(legend, st: dict) -> None:
    for text in legend.get_texts():
        text.set_color(st["fg"])
    frame = legend.get_frame()
    frame.set_facecolor(st["bg"])
    frame.set_edgecolor(st["grid"])


CHART_MIN_PX = 300   # px: the smallest chart canvas; with one title line, tick labels and an axis
                     # label the axes keep about 150 px (QA3 D6: 21-95 px at 1024x700). A lower
                     # pane scrolls (every page sits in a scroll area) instead of crushing the axes.


# Canvases whose re-fit to a new width waits for the end of ``hold_refits`` (None: not holding).
_held: list | None = None


@contextmanager
def hold_refits():
    """Hold the width re-fits of every canvas for the block, then re-fit each changed one once.

    A theme switch re-polishes every widget; scroll bars and margins change size meanwhile and a
    chart crossed its width band (and was re-plotted) several times per switch, about 40 matplotlib
    re-plots of 6 charts (1.0 s of the 1.9 s ``theme.apply``). Only the final width counts."""
    global _held
    if _held is not None:   # nested: the outer block re-fits
        yield
        return
    _held = []
    try:
        yield
    finally:
        waiting, _held = _held, None
        import shiboken6

        for canvas in dict.fromkeys(waiting):
            if shiboken6.isValid(canvas) and canvas._plot_band != canvas._band():
                canvas.restyle()


class ChartCanvas(FigureCanvasQTAgg):
    def __init__(self, parent=None, width=5.0, height=3.6, min_height: int = CHART_MIN_PX):
        self.figure = Figure(figsize=(width, height), dpi=100, layout="constrained")
        super().__init__(self.figure)
        self.setParent(parent)
        self.setMinimumHeight(min_height)
        self._last = None
        self._width_step = None
        self._plot_band = None   # (narrow, width step) the last chart was fitted to
        self.placeholder("Henüz veri yok")

    def _band(self) -> tuple:
        return _narrow(self.figure), _width_step(self.figure)

    def placeholder(self, text: str) -> None:
        self._last = ("placeholder", (text,), {})
        self.figure.doe_theme = theme.current()
        self.figure.clear()
        st = _st(self.figure)
        ax = self.figure.add_subplot(111)
        ax.axis("off")
        ax.text(0.5, 0.5, text, ha="center", va="center", color=st["muted"], fontsize=10, wrap=True)
        _finish(self.figure)
        self.draw_idle()

    def plot(self, func, *args, **kwargs) -> None:
        self._last = (func, args, kwargs)
        self.figure.doe_theme = theme.current()
        self.figure.clear()
        func(self.figure, *args, **kwargs)
        _finish(self.figure)
        self._plot_band = self._band()
        self.draw_idle()

    def restyle(self, stale_only: bool = False) -> None:
        """Redraw the last chart in the current theme (after a theme switch). ``stale_only``:
        skip a chart a page already redrew in the current theme (QA4 D2: drawn twice)."""
        if self._last is None:
            return
        if stale_only and getattr(self.figure, "doe_theme", None) == theme.current():
            return
        func, args, kwargs = self._last
        if func == "placeholder":
            self.placeholder(*args)
        else:
            self.plot(func, *args, **kwargs)

    def resizeEvent(self, event) -> None:
        """Re-draw when the width crosses ``NARROW_PX`` (legends change their column count) or
        moves to another ``WIDTH_STEP`` band (titles and tick labels are shortened to the width)."""
        before = (_narrow(self.figure), self._width_step)
        super().resizeEvent(event)
        self._width_step = _width_step(self.figure)
        if (_narrow(self.figure), self._width_step) != before and self._last is not None                 and self._last[0] != "placeholder":
            if _held is not None:
                _held.append(self)   # re-fitted once at the end of hold_refits
            else:
                self.restyle()


LABEL_CHARS = 48   # longest name shown in a chart title or axis label (QA2 D7: 65-character names)
TICK_CHARS = 22    # longest tick label (a term or response name)
ROTATED_TICK_CHARS = 20   # longest rotated tick label (a crowded coefficient chart)
REF_TICK = " (ref)"   # tick marker of a reference-level bar (the table writes "(referans)")
NARROW_PX = 520    # a figure narrower than this puts its legend in 2 columns
WIDTH_STEP = 120   # px: titles are re-fitted when the width changes by about this much


def short(text, limit: int = LABEL_CHARS) -> str:
    """``text`` shortened in the middle ('Sıcaklık İç Ortam…ığüşöç İlı'): start and end stay, so
    two long names that share a beginning remain distinguishable. Full names are in the
    tables and tooltips around the chart."""
    text = str(text)
    if len(text) <= limit:
        return text
    head = (limit - 1) * 3 // 5
    return text[:head].rstrip() + "…" + text[len(text) - (limit - 1 - head):].lstrip()


def _narrow(fig: Figure) -> bool:
    return fig.get_figwidth() * fig.dpi < NARROW_PX


def _width_step(fig: Figure) -> int:
    return int(fig.get_figwidth() * 100 // WIDTH_STEP)


def _chars(fig: Figure, pt: float = 6.8) -> int:
    """About how many characters of a bold 10 pt title fit across the figure (in inches, so the
    same at 2x HiDPI): titles stay on one line instead of wrapping into the axes' height."""
    return max(20, int(fig.get_figwidth() * 72 / pt) - 2)


def _title(ax, fig: Figure, template: str, label: str) -> None:
    """``template`` with ``{}`` replaced by ``label``, shortened (middle) so it fits one line:
    first by a character estimate, then by the measured width (a wrapped title took the axes'
    height in a low pane, QA3 D6)."""
    n = max(10, _chars(fig) - (len(template) - 2))
    ax.set_title(template.format(short(label, n)))
    try:
        renderer = fig.canvas.get_renderer()
    except AttributeError:
        return
    room = 0.8 * fig.get_figwidth() * fig.dpi   # centred over the axes, which the y label shifts right
    while n > 5 and ax.title.get_window_extent(renderer).width > room:
        n -= 3
        ax.set_title(template.format(short(label, n)))
    text = ax.get_title()
    k = len(text)
    while k > 12 and ax.title.get_window_extent(renderer).width > room:   # the fixed part is too long
        k -= 3
        ax.set_title(short(text, k))


def term_tick(term: str, abbreviations: dict | None = None, limit: int = 0) -> str:
    """Tick text of a model term: factors by their unique abbreviation (as the model editor shows
    them, ``model_editor.term_abbreviations``), each factor shortened on its own when the term is
    still longer than ``limit``, so the '*' of an interaction is never cut away (QA3)."""
    abbreviations = abbreviations or {}
    parts = []
    for token in str(term).split("*"):
        base, sep, power = token.partition("^")
        base = base.strip()
        parts.append((abbreviations.get(base, base), sep + power.strip() if sep else ""))
    text = "*".join(b + p for b, p in parts)
    if limit and len(text) > limit:
        # shorten the longest factor first, so a short one ('Time') stays whole
        budget = [len(b) for b, _ in parts]
        over = len(text) - limit
        while over > 0 and max(budget) > 4:
            budget[budget.index(max(budget))] -= 1
            over -= 1
        text = "*".join(short(b, n) + p for (b, p), n in zip(parts, budget))
    return text


def _clip01(v):
    return 0.0 if v is None or not np.isfinite(v) else max(min(float(v), 1.0), -0.2)


def summary_of_fit(fig: Figure, fits: dict) -> None:
    """Summary-of-fit plot, 4 bars: R2, Q2, model validity, reproducibility."""
    st = _st(fig)
    ax = fig.add_subplot(111)
    names = list(fits)
    keys = [("R2", "R2", "R2"), ("Q2", "Q2", "Q2"), ("model_validity", "validity", "Model geçerliliği"),
            ("reproducibility", "repro", "Tekrarlanabilirlik")]
    width = 0.8 / len(keys)
    x = np.arange(len(names))
    for k, (key, col, label) in enumerate(keys):
        vals = [_clip01(fits[n].model.summary.get(key)) for n in names]
        bars = ax.bar(x + (k - 1.5) * width, vals, width * 0.92, color=st["sof"][col], label=label)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, max(v, 0) + 0.015, f"{v:.2f}", ha="center", va="bottom",
                    fontsize=7, color=st["fg"])
    ax.set_xticks(x, [short(n, TICK_CHARS) for n in names])
    ax.set_ylim(-0.2 if any(_clip01(fits[n].model.summary.get("Q2")) < 0 for n in names) else 0, 1.12)
    ax.axhline(0, color=st["axis"], lw=0.8)
    _title(ax, fig, "{}", "Uyum özeti (Summary of fit)")
    # outside the axes, below the tick labels: constrained layout makes room, so the legend never
    # covers the response names (QA2 D6); 2 columns in a narrow pane
    fig.legend(loc="outside lower center", ncol=2 if _narrow(fig) else 4, fontsize=8, frameon=False)


def coefficient_plot(fig: Figure, fr, label: str, abbreviations: dict | None = None) -> None:
    """Scaled and centred (coded-unit) coefficients with 95 % CIs, constant left out. Terms are
    written with ``abbreviations`` (factor name -> unique abbreviation), as in the model editor.
    The reference level of a qualitative factor with k > 2 levels is a bar like the others, in the
    table's order (``engine.coefficient_entries``), its tick marked "(ref)"."""
    from doe_gui.engine import coefficient_entries

    st = _st(fig)
    ax = fig.add_subplot(111)
    rows = [c for c in coefficient_entries(fr.model) if c["term"] != "1"]
    if not rows:
        ax.axis("off")
        ax.text(0.5, 0.5, "Modelde yalnızca sabit terim var", ha="center", va="center", color=st["fg"])
        return
    names = [c["term"] for c in rows]
    vals = np.array([c["coef"] for c in rows])
    err = np.array([max(c["ci_high"] - c["coef"], 0.0) if np.isfinite(c["ci_high"]) else 0.0 for c in rows])
    colors = [st["point"] if (np.isfinite(c["ci_low"]) and (c["ci_low"] > 0 or c["ci_high"] < 0))
              else st["insignificant"] for c in rows]
    x = np.arange(len(rows))
    ax.bar(x, vals, color=colors, yerr=err, capsize=3, error_kw={"elinewidth": 1, "ecolor": st["fg"]})
    ax.axhline(0, color=st["axis"], lw=0.8)
    refs = [bool(c.get("reference")) for c in rows]

    def ticks_at(limit: int) -> list[str]:
        # the marker is added after shortening, so it is never cut away
        return [term_tick(n, abbreviations, max(limit - len(REF_TICK), 4) if ref else limit) + (REF_TICK if ref else "")
                for n, ref in zip(names, refs)]

    ticks = ticks_at(TICK_CHARS)
    crowded = len(rows) > 6 or sum(len(n) for n in ticks) > 45
    if crowded:   # rotated labels take height from the axes: shorter still (QA3 D6)
        ticks = ticks_at(ROTATED_TICK_CHARS)
    names = ticks
    ax.set_xticks(x, names, rotation=40 if crowded else 0, ha="right" if crowded else "center",
                  rotation_mode="anchor")
    ax.set_ylabel("Ölçekli katsayı")  # short: a long label is clipped in a low pane
    _title(ax, fig, "Katsayılar: {} (%95 GA)", label)   # GA = güven aralığı, as in the report


LABEL_POINTS_MAX = 50   # points labelled with their run number; more are drawn unlabelled (QA4 D2:
                         # 2000 text labels took 5 s per chart and are unreadable anyway; our choice)


def _point_size(n: int) -> float:
    return 28 if n <= LABEL_POINTS_MAX else 10


def _label_points(ax, st: dict, runs, xs, ys) -> None:
    if len(xs) > LABEL_POINTS_MAX:
        return
    for r, xv, yv in zip(runs, xs, ys):
        ax.annotate(str(r), (xv, yv), textcoords="offset points", xytext=(4, 3), fontsize=7, color=st["muted"])


def observed_vs_predicted(fig: Figure, fr, label: str) -> None:
    st = _st(fig)
    ax = fig.add_subplot(111)
    obs, pred = np.asarray(fr.observed), np.asarray(fr.predicted)
    ax.scatter(pred, obs, color=st["point"], s=_point_size(len(obs)), zorder=3)
    _label_points(ax, st, fr.run_order, pred, obs)
    lo, hi = float(min(obs.min(), pred.min())), float(max(obs.max(), pred.max()))
    pad = 0.05 * (hi - lo or 1.0)
    ax.plot([lo - pad, hi + pad], [lo - pad, hi + pad], color=st["ref"], lw=1, label="y = x")
    ax.set_xlabel("Tahmin edilen")
    ax.set_ylabel("Gözlenen")
    s = fr.model.summary
    _title(ax, fig, "Gözlenen - tahmin: {}" + f"  (R2 = {s['R2']:.3f}, N = {s['n']})", label)
    ax.legend(loc="upper left", fontsize=8)


def residual_normal_plot(fig: Figure, fr, label: str) -> None:
    """Standardised residuals (resid / s_res) against normal quantiles (Blom)."""
    st = _st(fig)
    ax = fig.add_subplot(111)
    res = np.asarray(fr.model.residuals, dtype=float)
    s = fr.model.s_residual
    std = res / s if np.isfinite(s) and s > 0 else res
    order = np.argsort(std)
    q = normal_quantiles(len(std))
    ax.scatter(std[order], q, color=st["point"], s=_point_size(len(std)), zorder=3)
    _label_points(ax, st, np.asarray(fr.run_order)[order], std[order], q)
    lim = max(3.0, float(np.abs(std).max()) * 1.1) if len(std) else 3.0
    ax.plot([-lim, lim], [-lim, lim], color=st["ref"], lw=1)
    for v in (-4, 4):
        ax.axvline(v, color=st["muted"], lw=0.6, ls="--")
    ax.set_xlabel("Standartlaştırılmış artık")
    # short on purpose: the long 'Normal dağılım yüzdeliği (z)' was clipped in a low chart pane
    ax.set_ylabel(NPP_YLABEL)
    _title(ax, fig, "Artıkların normal olasılık grafiği: {}", label)


NPP_YLABEL = "Normal yüzdelik (z)"
INFEASIBLE_HATCH = "//"


def _shade_infeasible(ax, st: dict, X, Y, V):
    """Hatch the part of the plot where the constraint violation ``V`` is > 0 and draw its edge
    (the level-0 line of the continuous field, straight for a linear constraint). Returns the
    legend patch, or None when ``V`` is None or nothing is outside (the plot is unchanged)."""
    if V is None:
        return None
    V = np.asarray(V, dtype=float)
    if not np.any(V > 0):
        return None
    from matplotlib.colors import to_rgba
    from matplotlib.patches import Patch

    fill = to_rgba(st["infeasible"], st["infeasible_alpha"])
    shade = ax.contourf(X, Y, V, levels=[0.0, max(float(V.max()), 1e-12)], colors=[fill],
                        hatches=[INFEASIBLE_HATCH], zorder=2)
    shade.set_edgecolor(st["infeasible_edge"])   # the hatch takes the edge colour
    shade.set_linewidth(0.0)
    if np.any(V <= 0):
        ax.contour(X, Y, V, levels=[0.0], colors=[st["infeasible_edge"]], linewidths=1.4, zorder=3)
    return Patch(facecolor=fill, edgecolor=st["infeasible_edge"], hatch=INFEASIBLE_HATCH, label=INFEASIBLE_LABEL)
SWEET_COLORS = theme.CHARTS["print"]["sweet"]  # none / some / all goals met (report colours)


def sweet_spot(fig: Figure, X, Y, classes, n_goals: int, xlabel: str, ylabel: str, title: str,
               point=None, infeasible=None) -> None:
    """Sweet-spot map: regions coloured by how many response goals are met;
    ``infeasible`` (``engine.infeasible_field``) hatches the part outside the constraints."""
    from matplotlib.colors import ListedColormap
    from matplotlib.patches import Patch

    st = _st(fig)
    colors = st["sweet"]
    ax = fig.add_subplot(111)
    ax.pcolormesh(X, Y, classes, cmap=ListedColormap(colors), vmin=-0.5, vmax=2.5, shading="auto")
    labels = ["Hiçbir hedef karşılanmıyor",
              (f"Bazı hedefler karşılanıyor ({'1' if n_goals == 2 else f'1-{n_goals - 1}'} / {n_goals})"
               if n_goals > 1 else None),
              f"Tüm hedefler karşılanıyor ({n_goals} / {n_goals}): sweet spot"]
    handles = [Patch(facecolor=c, edgecolor=st["edge"], label=lab) for c, lab in zip(colors, labels) if lab]
    shade = _shade_infeasible(ax, st, X, Y, infeasible)
    if shade is not None:
        handles.append(shade)
    if point is not None:
        (h,) = ax.plot([point[0]], [point[1]], marker="*", color=st["star"], markersize=14, linestyle="none",
                       markeredgecolor=st["marker_edge"], label="Optimum")
        handles.append(h)
    # outside the axes, below: constrained layout makes room for it (no overlap with the x label)
    legend = fig.legend(handles=handles, loc="outside lower center", ncol=2, fontsize=8, frameon=False)
    try:   # two columns wider than the figure: one column, so no entry is cut at the edge (QA3 N1)
        too_wide = legend.get_window_extent(fig.canvas.get_renderer()).width > fig.get_figwidth() * fig.dpi - 4
    except AttributeError:
        too_wide = False
    if too_wide:
        legend.remove()
        fig.legend(handles=handles, loc="outside lower center", ncol=1, fontsize=8, frameon=False)
    ax.grid(False)
    ax.set_xlabel(short(xlabel))
    ax.set_ylabel(short(ylabel))
    _title(ax, fig, "{}", title)


def figure_png(func, *args, width: float = 6.4, height: float = 4.0, dpi: int = 110, **kwargs) -> bytes:
    """Render one of the chart functions above to PNG bytes (report). Agg canvas, no Qt."""
    import io

    from matplotlib.backends.backend_agg import FigureCanvasAgg

    fig = Figure(figsize=(width, height), dpi=dpi, layout="constrained")
    fig.doe_theme = "print"  # the report is a printed document: white paper (theme.CHARTS["print"])
    FigureCanvasAgg(fig)
    func(fig, *args, **kwargs)
    _finish(fig)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor=theme.CHARTS["print"]["bg"])
    return buf.getvalue()


def contour(fig: Figure, X, Y, Z, xlabel: str, ylabel: str, title: str, optimum=None,
            infeasible=None) -> None:
    """Predicted-response contours; ``infeasible`` (``engine.infeasible_field``) hatches the
    part outside the constraints (None: drawn exactly as without constraints)."""
    st = _st(fig)
    ax = fig.add_subplot(111)
    cs = ax.contourf(X, Y, Z, levels=14, cmap=st["cmap"])
    lines = ax.contour(X, Y, Z, levels=7, colors=st["contour_line"], linewidths=0.6)
    ax.clabel(lines, inline=True, fontsize=7, fmt="%.3g")
    fig.colorbar(cs, ax=ax, shrink=0.9)
    shade = _shade_infeasible(ax, st, X, Y, infeasible)
    if optimum is not None:
        ax.plot([optimum[0]], [optimum[1]], marker="*", color=st["star"], markersize=14,
                markeredgecolor=st["marker_edge"], label="Optimum")
    if shade is not None:
        # below the axes (like the sweet-spot legend): inside, it would cover the region it explains
        handles = ax.get_legend_handles_labels()[0] + [shade]
        fig.legend(handles=handles, loc="outside lower center", ncol=len(handles), fontsize=8, frameon=False)
    elif optimum is not None:
        ax.legend(loc="upper right", fontsize=8)
    ax.grid(False)
    ax.set_xlabel(short(xlabel))
    ax.set_ylabel(short(ylabel))
    _title(ax, fig, "{}", title)
