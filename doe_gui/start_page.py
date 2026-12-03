"""Start screen: three big tiles (new design with the wizard, open, example) and the
recent projects, so the first action is obvious. Built at start-up: Qt only, no engine import."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (QGridLayout, QGroupBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QSizePolicy, QToolButton, QVBoxLayout)

from doe_gui import APP_NAME, icons, theme
from doe_gui.about import credits_html
from doe_gui.pages.base import BasePage, plain_label
from doe_gui.texts import START_STEPS, TIPS_START

TILES = (("wizard", "Yeni tasarım\n(sihirbaz)", "new_design"),
         ("open", "Proje aç...", "open_project_dialog"),
         ("example", "Örnek proje", "open_example"))


TILE = QSize(190, 140)   # a start tile; narrower (down to TILE_MIN_WIDTH) in a small window (QA2 D6)
TILE_MIN_WIDTH = 150


class _Tile(QToolButton):
    def sizeHint(self) -> QSize:
        return QSize(TILE)

    def minimumSizeHint(self) -> QSize:
        return QSize(TILE_MIN_WIDTH, TILE.height())


class StartPage(BasePage):
    title = "Başlangıç"
    hint = ""

    def __init__(self, main):
        super().__init__(main)
        head = QLabel(f"{APP_NAME}: ne yapmak istiyorsunuz?")
        head.setObjectName("startTitle")
        self.body.addWidget(head)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.tiles: dict[str, QToolButton] = {}
        for key, text, slot in TILES:
            b = _Tile()
            b.setObjectName("startTile")
            b.setText(text)
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setFixedHeight(TILE.height())
            b.setMaximumWidth(TILE.width())
            b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)   # may shrink to TILE_MIN_WIDTH
            b.setIconSize(QSize(48, 48))
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(TIPS_START[key])
            b.setAccessibleName(text.replace("\n", " "))
            b.clicked.connect(lambda _=False, s=slot: getattr(self.main, s)())
            self.tiles[key] = b
            row.addWidget(b)
        row.addStretch(1)
        self.body.addLayout(row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        recent = QGroupBox("Son kullanılan projeler")
        rv = QVBoxLayout(recent)
        self.recent = QListWidget()
        self.recent.setObjectName("recentList")
        self.recent.itemActivated.connect(lambda it: self.main.open_project(it.data(Qt.UserRole)))
        rv.addWidget(self.recent, 1)
        self.recent_empty = plain_label("Henüz kayıtlı proje yok. Kaydettiğiniz veya açtığınız projeler burada "
                                        "listelenir; açmak için çift tıklayın.")
        self.recent_empty.setObjectName("pageHint")
        self.recent_empty.setWordWrap(True)
        rv.addWidget(self.recent_empty)
        grid.addWidget(recent, 0, 0)
        how = QGroupBox("Nasıl çalışır?")
        hv = QVBoxLayout(how)
        steps = QLabel(START_STEPS)  # static rich text, no project data
        steps.setTextFormat(Qt.RichText)
        steps.setWordWrap(True)
        steps.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        steps.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        hv.addWidget(steps)
        grid.addWidget(how, 0, 1)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.body.addLayout(grid, 1)
        self.credits = QLabel(credits_html())   # static rich text (doe_gui.about), every value escaped
        self.credits.setObjectName("startCredits")
        self.credits.setTextFormat(Qt.RichText)
        self.credits.setOpenExternalLinks(True)
        self.credits.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.credits.setWordWrap(True)
        self.body.addWidget(self.credits)
        self.restyle()

    def restyle(self) -> None:
        for key, b in self.tiles.items():
            b.setIcon(icons.icon(key, theme.icon_color(key), size=48))

    def refresh(self) -> None:
        self.recent.clear()
        files = self.main.recent_files()
        for path in files:
            it = QListWidgetItem(f"{Path(path).stem}    —    {path}")  # item text is never rich text
            it.setData(Qt.UserRole, path)
            it.setToolTip(path)
            self.recent.addItem(it)
        self.recent.setVisible(bool(files))
        self.recent_empty.setVisible(not files)
