"""Locate bundled data both in a source checkout and in the PyInstaller build.

Frozen (PyInstaller onedir): data files live under ``sys._MEIPASS``; the PyInstaller spec
copies ``examples/*`` to ``examples/`` and ``doe_gui/assets`` to
``doe_gui/assets``. Source checkout: the repository root.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def base_dir() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[1]


def examples_dir() -> Path:
    return base_dir() / "examples"


def asset(name: str) -> Path:
    if is_frozen():
        return base_dir() / "doe_gui" / "assets" / name
    return Path(__file__).resolve().parent / "assets" / name


def user_data_dir() -> Path:
    """Per-user folder for the log file (``%LOCALAPPDATA%\\DeneyTasarlaVi``)."""
    from doe_gui import APP_ID

    root = os.environ.get("LOCALAPPDATA") or str(Path.home())
    path = Path(root) / APP_ID
    path.mkdir(parents=True, exist_ok=True)
    return path
