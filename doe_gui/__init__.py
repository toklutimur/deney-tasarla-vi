"""Deney Tasarla Vi (Design Your Experiment Vi): a desktop GUI (PySide6) on top of the ``doe`` engine.

The GUI never computes statistics itself: every design, fit and optimisation
goes through ``doe`` (see ``doe_gui.engine``), so the numbers equal the CLI's.
"""

__version__ = "2.0.0"
APP_NAME = "Deney Tasarla Vi"            # the Turkish name, shown in the UI
APP_NAME_EN = "Design Your Experiment Vi"  # the English name (About, README, installer)
APP_ID = "DeneyTasarlaVi"                # technical id: exe, settings, log folder, ProgIds
FILE_SUFFIX = ".doeproj"
