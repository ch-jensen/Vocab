"""Light and dark mode: the colours, following the system or the user's choice."""

import os

import pytest

pytest.importorskip("PySide6.QtWidgets")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings                       # noqa: E402
from PySide6.QtGui import QPalette                         # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel         # noqa: E402

from vocab.gui import theme                                # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    from vocab.gui.app import VocabApplication
    # Never touch the user's own setting.
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    monkeypatch.setattr(theme, "_settings", lambda: settings)
    application = QApplication.instance() or VocabApplication([])
    yield application
    theme.apply(application, theme.LIGHT)                  # leave other tests in light mode


def test_stylesheets_are_complete():
    for colours in (theme.LIGHT, theme.DARK):
        sheet = theme.stylesheet(colours)
        assert "$" not in sheet and colours.surface in sheet and colours.accent in sheet


def test_inline_colours_are_distinct_in_each_mode():
    """An old colour value must say which colour it was, so it can be swapped."""
    for colours in (theme.LIGHT, theme.DARK):
        values = [getattr(colours, name).lower() for name in theme.INLINE]
        values += [v.lower() for pair in colours.pills.values() for v in pair]
        assert len(values) == len(set(values)), colours.dark
    assert set(theme.LIGHT.pills) == set(theme.DARK.pills)


def test_switching_recolours_open_windows(app):
    theme.apply(app, theme.LIGHT)
    label = QLabel(f'<span style="color:{theme.C.muted}">You wrote</span> '
                   f'<span style="color:{theme.C.bad}">✗</span>')
    label.setStyleSheet(f"color: {theme.C.good};")
    label.show()
    theme.apply(app, theme.DARK)
    assert theme.C.dark and theme.DARK.muted in label.text() and theme.DARK.bad in label.text()
    assert theme.DARK.good in label.styleSheet()
    assert app.palette().color(QPalette.Window).lightness() < 60
    assert theme.DARK.surface in app.styleSheet()
    theme.apply(app, theme.LIGHT)                          # and back
    assert theme.LIGHT.muted in label.text() and theme.LIGHT.good in label.styleSheet()
    assert app.palette().color(QPalette.Window).lightness() > 200
    label.close()


def test_appearance_choice(app, monkeypatch):
    monkeypatch.setattr(theme, "system_is_dark", lambda _app: True)
    assert theme.appearance() == "system"
    theme.follow(app)
    assert theme.C.dark                                    # follows the (dark) system
    theme.set_appearance(app, "light")
    assert not theme.C.dark and theme.appearance() == "light"
    theme._system_changed(app)                             # a chosen mode ignores the system
    assert not theme.C.dark
    theme.set_appearance(app, "system")
    assert theme.C.dark
    monkeypatch.setattr(theme, "system_is_dark", lambda _app: False)
    theme._system_changed(app)                             # the system turns light
    assert not theme.C.dark


def test_view_menu(app, tmp_path, monkeypatch):
    from vocab.gui.app import MainWindow
    from vocab.store import Store
    monkeypatch.setattr(theme, "system_is_dark", lambda _app: False)
    with Store(tmp_path / "user.sqlite") as store:
        win = MainWindow(store)
        assert win.appearance_actions["system"].isChecked()
        win.appearance_actions["dark"].trigger()
        assert theme.C.dark and theme.appearance() == "dark"
        win.appearance_actions["light"].trigger()
        assert not theme.C.dark
        win.close()


def test_dialog_html_in_dark_mode(app):
    theme.apply(app, theme.DARK)
    assert theme.themed(f"color: {theme.LIGHT.muted}") == f"color: {theme.DARK.muted}"
    theme.apply(app, theme.LIGHT)
    assert theme.themed("color: #718096") == "color: #718096"
