"""Line icons drawn with QPainter (no image files, no new dependency).

Named icons for the toolbar, the project tree, the document windows, the start tiles and the
wizard's objective tiles. One style for the whole set, after VS Code's codicons: a 16 x 16 logical
grid with a 2-unit margin, one round-capped, round-joined pen and a few filled dots, never a filled
area. The pen keeps the same optical weight at every size (``stroke_px``: 1.5 px at 16 px, up to
2.5 px at 40 px and more); the colour is the icon's accent (``theme.icon_color``: each page type and
action has its own hue, 2.0), one colour per icon. Drawn at 2x device pixels so they stay sharp on high-DPI screens; ``icon`` adds a disabled
state in the theme's ``disabled_fg`` (Qt's own greying is too faint on a dark background).
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

GRID = 16    # logical drawing grid (units)
SIZE = 24    # default icon size in logical pixels (toolbar)
SCALE = 2    # device pixels per logical pixel


def stroke_px(size: int) -> float:
    """Pen width in logical pixels for an icon of ``size`` px: 1.5 px at 16 px, growing slowly
    (size / 12) and capped at 2.5 px, so a 48 px start tile does not look three times as heavy."""
    return min(2.5, max(1.5, size / 12))


def _p(x: float, y: float) -> QPointF:
    return QPointF(x, y)


def _dot(p: QPainter, x: float, y: float, r: float) -> None:
    """A filled dot in the pen's colour (no outline: its size does not depend on the pen)."""
    p.save()
    p.setBrush(p.pen().color())
    p.setPen(Qt.NoPen)
    p.drawEllipse(_p(x, y), r, r)
    p.restore()


def _path(*pts) -> QPainterPath:
    path = QPainterPath()
    path.moveTo(*pts[0])
    for q in pts[1:]:
        path.lineTo(*q)
    return path


def _home(p: QPainter) -> None:  # Başlangıç
    p.drawPolyline([_p(2, 7.5), _p(8, 2.5), _p(14, 7.5)])
    p.drawPolyline([_p(3.75, 6.25), _p(3.75, 13.5), _p(12.25, 13.5), _p(12.25, 6.25)])
    p.drawPolyline([_p(6.75, 13.5), _p(6.75, 9.75), _p(9.25, 9.75), _p(9.25, 13.5)])


def _wizard(p: QPainter) -> None:  # Yeni tasarım: a factorial square with a centre point and a spark
    p.drawRect(QRectF(2.75, 5.75, 7, 7))
    for x, y in ((2.75, 5.75), (9.75, 5.75), (2.75, 12.75), (9.75, 12.75), (6.25, 9.25)):
        _dot(p, x, y, 1.15)
    p.drawLine(_p(12.5, 2.25), _p(12.5, 5.75))
    p.drawLine(_p(10.75, 4), _p(14.25, 4))


def _folder(p: QPainter) -> None:  # Aç
    path = _path((2, 4), (6, 4), (7.5, 5.5), (14, 5.5), (14, 12.5), (2, 12.5))
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(_p(2, 7.75), _p(14, 7.75))


def _save(p: QPainter) -> None:  # Kaydet: a floppy disk
    p.drawRoundedRect(QRectF(2.5, 2.5, 11, 11), 1.5, 1.5)
    p.drawPolyline([_p(5, 2.5), _p(5, 5.5), _p(11, 5.5), _p(11, 2.5)])
    p.drawPolyline([_p(4.75, 13.5), _p(4.75, 9), _p(11.25, 9), _p(11.25, 13.5)])


def _sliders(p: QPainter) -> None:  # Faktörler
    for y, x in ((4, 10.25), (8, 5.5), (12, 9)):
        p.drawLine(_p(2, y), _p(14, y))
        _dot(p, x, y, 1.75)


def _target(p: QPainter) -> None:  # Yanıtlar
    c = _p(8, 8)
    p.drawEllipse(c, 5.75, 5.75)
    p.drawEllipse(c, 3, 3)
    _dot(p, 8, 8, 1.1)


def _table(p: QPainter) -> None:  # Çalışma Tablosu
    p.drawRoundedRect(QRectF(2, 3, 12, 10), 1.5, 1.5)
    p.drawLine(_p(2, 6.5), _p(14, 6.5))
    p.drawLine(_p(2, 9.75), _p(14, 9.75))
    p.drawLine(_p(6, 3), _p(6, 13))
    p.drawLine(_p(10, 3), _p(10, 13))


def _bars(p: QPainter) -> None:  # Analiz
    p.drawLine(_p(2, 13.5), _p(14, 13.5))
    for x, top in ((3.5, 8.5), (6.9, 3.5), (10.3, 6.5)):
        p.drawRect(QRectF(x, top, 2.2, 13.5 - top))


def _peak(p: QPainter) -> None:  # Optimizasyon: a response curve and its maximum
    path = QPainterPath()
    path.moveTo(2, 12.5)
    path.cubicTo(5.5, 12.5, 6, 4, 8, 4)
    path.cubicTo(10, 4, 10.5, 12.5, 14, 12.5)
    p.drawPath(path)
    _dot(p, 8, 4, 1.5)
    p.drawLine(_p(8, 7), _p(8, 14))


def _report(p: QPainter) -> None:  # Rapor: a page with lines
    path = _path((3.5, 2), (9.5, 2), (12.5, 5), (12.5, 14), (3.5, 14))
    path.closeSubpath()
    p.drawPath(path)
    p.drawPolyline([_p(9.5, 2), _p(9.5, 5), _p(12.5, 5)])
    for y in (7.75, 10, 12):
        p.drawLine(_p(5.75, y), _p(10.25, y))


def _notes(p: QPainter) -> None:  # Notlar: a pencil on a line
    path = _path((3, 11), (10, 4), (12, 6), (5, 13), (2.75, 13.25))
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(_p(8.5, 5.5), _p(10.5, 7.5))
    p.drawLine(_p(8.5, 14), _p(14, 14))


def _flask(p: QPainter) -> None:  # Örnek proje
    path = QPainterPath()
    path.moveTo(6, 2)
    path.lineTo(6, 6)
    path.lineTo(2.75, 12)
    path.quadTo(2.25, 13.5, 3.75, 13.5)
    path.lineTo(12.25, 13.5)
    path.quadTo(13.75, 13.5, 13.25, 12)
    path.lineTo(10, 6)
    path.lineTo(10, 2)
    p.drawPath(path)
    p.drawLine(_p(5, 2), _p(11, 2))
    p.drawLine(_p(4.5, 9.5), _p(11.5, 9.5))


def _magnifier(p: QPainter) -> None:  # Tarama
    p.drawEllipse(_p(6.75, 6.75), 4.5, 4.5)
    p.drawLine(_p(10.1, 10.1), _p(13.75, 13.75))


def _network(p: QPainter) -> None:  # Sistem karakterizasyonu: interacting factors
    pts = [_p(8, 2.75), _p(12.75, 11.75), _p(3.25, 11.75), _p(8, 8.5)]
    for a in range(3):
        p.drawLine(pts[a], pts[(a + 1) % 3])
        p.drawLine(pts[a], pts[3])
    for q in pts:
        _dot(p, q.x(), q.y(), 1.35)


def _rsm(p: QPainter) -> None:  # Optimizasyon (RSM): contour lines around an optimum
    c = _p(8, 8)
    p.drawEllipse(c, 6, 4.75)
    p.drawEllipse(c, 3.25, 2.4)
    _dot(p, 8, 8, 1.1)


def _shield(p: QPainter) -> None:  # Sağlamlık doğrulama
    path = QPainterPath()
    path.moveTo(8, 2)
    path.lineTo(13, 3.75)
    path.cubicTo(13, 9, 11, 12, 8, 14)
    path.cubicTo(5, 12, 3, 9, 3, 3.75)
    path.closeSubpath()
    p.drawPath(path)
    p.drawPolyline([_p(5.5, 8), _p(7.25, 9.75), _p(10.5, 6.25)])


DRAW = {
    "start": _home, "wizard": _wizard, "open": _folder, "save": _save,
    "factors": _sliders, "responses": _target, "worksheet": _table, "analysis": _bars,
    "optimize": _peak, "report": _report, "notes": _notes, "example": _flask,
    "screening": _magnifier, "characterization": _network, "rsm": _rsm, "robustness": _shield,
}


def pixmap(name: str, color: str, size: int = SIZE) -> QPixmap:
    pm = QPixmap(size * SCALE, size * SCALE)
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(SCALE)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / GRID, size / GRID)
    pen = QPen(QColor(color), stroke_px(size) * GRID / size)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    DRAW[name](p)
    p.end()
    return pm


def icon(name: str, color: str, color_on: str | None = None, size: int = SIZE,
         color_disabled: str | None = None) -> QIcon:
    """Icon in ``color``; ``color_on`` (checked state, e.g. a selected tile) when given; the
    disabled state in ``color_disabled`` (default: the theme's ``disabled_fg``)."""
    if color_disabled is None:
        from doe_gui import theme

        color_disabled = theme.color("disabled_fg")
    ic = QIcon()
    off = pixmap(name, color, size)
    ic.addPixmap(off, QIcon.Normal, QIcon.Off)
    ic.addPixmap(off, QIcon.Active, QIcon.Off)
    if color_on:
        on = pixmap(name, color_on, size)
        ic.addPixmap(on, QIcon.Normal, QIcon.On)
        ic.addPixmap(on, QIcon.Active, QIcon.On)
    dis = pixmap(name, color_disabled, size)
    ic.addPixmap(dis, QIcon.Disabled, QIcon.Off)
    ic.addPixmap(dis, QIcon.Disabled, QIcon.On)
    return ic
