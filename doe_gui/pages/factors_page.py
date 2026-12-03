"""Faktörler and Yanıtlar windows: the wizard's grids (``doe_gui.grids``) on the open project.
The Faktörler window also holds the constraint grid (``project.constraints``), visible while
the project has a constraint."""

from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout, QWidget

from doe_gui.grids import ConstraintGrid, FactorGrid, ResponseGrid
from doe_gui.pages.base import BasePage, plain_label


class _GridPage(BasePage):
    grid_class = FactorGrid

    def __init__(self, main):
        super().__init__(main)
        self.grid = self.grid_class(lambda: self.main.project, before=main.record_undo, after=main.mark_dirty,
                                    message=main.show_message)
        self.body.addWidget(self.grid, 1)
        # the names tests and the help refer to
        self.table = self.grid.table
        self.errors = self.grid.errors
        self.add_btn = self.grid.new_btn
        self.remove_btn = self.grid.remove_btn

    def refresh(self) -> None:
        self.grid.refresh()

    def add_row(self, name: str | None = None) -> None:
        self.grid.add_row(name)

    def remove_selected(self) -> None:
        self.grid.remove_selected()


class FactorsPage(_GridPage):
    title = "Faktörler"
    hint = ("İncelediğiniz değişkenler. Ayarlar sütununa nicel faktör için alt ve üst değeri (ör. 40 – 60), nitel "
            "faktör için seviyeleri virgülle ayırarak (ör. A, B, C) yazın. Ondalık ayırıcı olarak virgül veya nokta "
            "kullanılabilir.")
    grid_class = FactorGrid

    def __init__(self, main):
        super().__init__(main)
        self.grid.after = self._factors_changed
        # shown only while the project has a constraint (Tasarım → Deney bölgesi kısıtı ekle adds
        # the first one), so a project without constraints looks as in 1.4
        self.constraint_section = QWidget()
        cl = QVBoxLayout(self.constraint_section)
        cl.setContentsMargins(0, 6, 0, 0)
        title = plain_label("Kısıtlar (deney bölgesi)")
        title.setObjectName("stepTitle")
        cl.addWidget(title)
        self.constraints = ConstraintGrid(lambda: self.main.project, before=main.record_undo,
                                          after=self._constraints_changed, message=main.show_message)
        self.constraints.setMinimumHeight(150)
        cl.addWidget(self.constraints)
        self.body.addWidget(self.constraint_section)
        self.constraint_table = self.constraints.table
        self.constraint_section.setVisible(bool(main.project.constraints))

    def _constraints_changed(self) -> None:
        # the fitted models do not depend on the constraints; only the optimum does
        self.main.opt_result = None
        self.main.mark_dirty(invalidate=False)
        self.constraint_section.setVisible(bool(self.main.project.constraints))

    def _factors_changed(self) -> None:
        self.main.mark_dirty()
        self.constraints.refresh()  # new, renamed or removed factors change the coefficient columns

    def refresh(self) -> None:
        super().refresh()
        self.constraints.refresh()
        self.constraint_section.setVisible(bool(self.main.project.constraints))


class ResponsesPage(_GridPage):
    title = "Yanıtlar"
    hint = ("Ölçeceğiniz sonuçlar (ör. verim, safsızlık). Her yanıt çalışma tablosunda yeşil başlıklı bir sütun "
            "olur; Amaç, Min, Hedef ve Maks optimizasyonda kullanılır.")
    grid_class = ResponseGrid
