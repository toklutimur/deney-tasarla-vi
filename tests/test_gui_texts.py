"""User-facing messages stay Turkish: no Python exception text, no doubled phrases."""

import pytest

pytest.importorskip("PySide6")

from doe_gui import engine  # noqa: E402
from doe_gui.project import Project, ProjectError  # noqa: E402


@pytest.mark.parametrize("version", ["abc", "1.5", [1], None, True])
def test_non_numeric_format_version_is_a_turkish_message(version):
    d = Project().to_dict()
    d["format_version"] = version
    with pytest.raises(ProjectError) as e:
        Project.from_dict(d)
    text = str(e.value)
    assert "format_version" in text and "tam sayı" in text
    assert "invalid literal" not in text and "int()" not in text


def test_integral_format_version_still_loads():
    d = Project().to_dict()
    d["format_version"] = 1.0
    assert Project.from_dict(d).name == "Yeni proje"


def test_low_level_error_detail_is_turkish(monkeypatch):
    """Any unexpected low-level error while loading is wrapped without its English text."""
    d = Project().to_dict()

    def boom(_d):
        raise ValueError("could not convert string to float: 'x'")

    monkeypatch.setattr("doe_gui.project._check_types", boom)
    with pytest.raises(ProjectError) as e:
        Project.from_dict(d)
    assert "could not convert" not in str(e.value) and "geçersiz değer" in str(e.value)


@pytest.mark.parametrize("key, word", [("fixed", "sabit değeri"), ("lower", "alt sınırı"),
                                       ("upper", "üst sınırı")])
def test_optimizer_limit_message_has_no_doubled_phrase(key, word):
    p = engine.example_project()
    fits = engine.fit_all(p)
    p.optimizer["limits"] = {"Temperature": {key: "abc"}}
    with pytest.raises(engine.EngineInputError) as e:
        engine.run_optimization(p, fits)
    text = str(e.value)
    assert f"'Temperature' faktörünün {word} sayı değil" in text
    assert "değer değeri" not in text and "değeri değeri" not in text
