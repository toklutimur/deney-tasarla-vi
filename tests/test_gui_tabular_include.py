"""The GUI import path (tabular._include) accepts Turkish upper-case include values."""
import pytest

from doe_gui import tabular
from doe_gui.project import ProjectError


def test_gui_import_include_turkish_uppercase():
    for v in ("DAHİL", "Dahil", "DAHIL"):
        assert tabular._include(v, 2) is True, v
    for v in ("HARİÇ", "HARIÇ", "Hariç"):
        assert tabular._include(v, 2) is False, v
    with pytest.raises(ProjectError):
        tabular._include("belki", 2)
