"""Light and dark colours, following the system's setting (or the user's choice).

Every colour of the interface is named here, once for light and once for dark
mode. Code asks for a name (``C.muted``), never for a hex value, so the whole app
changes when the mode changes. ``View → Appearance`` chooses System, Light or Dark.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from string import Template

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QLabel, QStyleFactory, QWidget

APPEARANCES = ("system", "light", "dark")


@dataclass
class Colours:
    dark: bool
    window: str           # the page background
    surface: str          # cards, tiles, buttons, menus
    input: str            # text fields and lists
    text: str
    muted: str            # secondary text
    border: str           # light lines and card edges
    border_strong: str    # button and field edges
    hover: str            # background under the mouse (⋯ button)
    more: str             # the ⋯ button
    disabled: str
    accent: str           # amber: the word asked, Study, focus
    accent_hover: str
    accent_text: str      # text on the accent colour
    accent_faded: str     # Study when there is nothing to study
    accent_soft: str      # the selected deck card
    accent_border: str    # a deck card under the mouse
    selection: str        # selected menu item or table row
    quiet: str            # the "Import deck…" link
    link: str
    good: str             # new words, correct answers
    bad: str              # learning, wrong answers
    series: str           # charts; mature words
    series_hover: str
    young: str            # young words
    track: str            # empty part of progress bars
    axis: str
    chart_text: str
    pills: dict = field(default_factory=dict)   # corpus -> (background, text)


LIGHT = Colours(
    dark=False, window="#efefef", surface="#ffffff", input="#ffffff", text="#1a202c",
    muted="#718096", border="#e2e8f0", border_strong="#cbd5e0", hover="#edf2f7", more="#4a5568",
    disabled="#a0aec0", accent="#b7791f", accent_hover="#9c6519", accent_text="#ffffff",
    accent_faded="#ead9bd", accent_soft="#fffaf0", accent_border="#d6b37a", selection="#fbe3b0",
    quiet="#8a5a12", link="#2a5db0", good="#2f855a", bad="#c53030", series="#2a78d6",
    series_hover="#1f5fae", young="#8fbbee", track="#e8e7e2", axis="#d5d4cf",
    chart_text="#52514e",
    pills={"bhsa": ("#fbefd9", "#7a4e0c"), "n1904": ("#e3eefb", "#1d5aa6"),
           "": ("#edf2f7", "#4a5568")})

DARK = Colours(
    dark=True, window="#1e1f22", surface="#2a2c31", input="#30333a", text="#e8e6e3",
    muted="#9aa3b1", border="#3a3d44", border_strong="#4b4f57", hover="#363940", more="#b6bcc6",
    disabled="#666c76", accent="#d9a441", accent_hover="#e6b85e", accent_text="#1e1f22",
    accent_faded="#5b4b2d", accent_soft="#33291a", accent_border="#8a6a30", selection="#5a4520",
    quiet="#e6b85e", link="#7fb0f0", good="#5cc28a", bad="#f07575", series="#5b9cf0",
    series_hover="#86b6f5", young="#2f5b91", track="#3a3d44", axis="#4b4f57",
    chart_text="#b6bcc6",
    pills={"bhsa": ("#4a3a1c", "#f0c879"), "n1904": ("#1f3550", "#a3c8f5"),
           "": ("#363940", "#c8ced8")})

# The colours in use; replaced (in place) when the mode changes.
C = replace(LIGHT)

# The base font size is set with QApplication.setFont, not here: a font size in
# the style sheet would override the large Hebrew fonts set on labels.
STYLE = Template("""
QLabel#title { font-size: 20pt; font-weight: 600; }
QLabel#subtitle { font-size: 14pt; font-weight: 600; }
QLabel#muted { color: $muted; }
QFrame#rule { color: $border; }
QLineEdit { padding: 8px; font-size: 14pt; border: 1px solid $border_strong; border-radius: 6px;
            background: $input; color: $text; }
QLineEdit:focus { border-color: $accent; }
QLineEdit#chapters { padding: 0px 6px; font-size: 11pt; border-radius: 3px; }
QPushButton { padding: 7px 16px; border: 1px solid $border_strong; border-radius: 6px;
              background: $surface; color: $text; }
QPushButton:hover { border-color: $accent; }
QPushButton:focus { border: 2px solid $accent; }
QPushButton:disabled { color: $disabled; }
QPushButton:flat { border: none; background: transparent; }
QProgressBar { background: $track; border: none; border-radius: 5px; }
QProgressBar::chunk { background: $series; border-radius: 5px; }
QFrame#tile { background: $surface; border: 1px solid $border; border-radius: 8px; }
QLabel#tileValue { font-size: 20pt; font-weight: 600; }
QFrame#deckCard { background: $surface; border: 1px solid $border; border-radius: 10px; }
QFrame#deckCard:hover { border-color: $accent_border; }
QFrame#deckCard[selected="true"] { border: 2px solid $accent; background: $accent_soft; }
QLabel#deckName { font-size: 13.5pt; font-weight: 600; }
QToolButton#more { border: none; border-radius: 6px; color: $more; font-size: 18pt; font-weight: 700;
                   padding: 0px 6px 4px 6px; }
QToolButton#more:hover { background: $hover; color: $text; }
QToolButton#more::menu-indicator { image: none; width: 0px; }
QToolButton#askAi { background: $surface; color: $text; border: 1px solid $border_strong;
                    border-radius: 16px; padding: 6px 30px 6px 12px; }
QToolButton#askAi:hover { border-color: $accent; background: $accent_soft; }
QToolButton#askAi::menu-button { border: none; width: 26px; }
QMenu { background: $surface; color: $text; border: 1px solid $border; border-radius: 8px;
        padding: 4px; }
QMenu::item { padding: 6px 22px 6px 14px; border-radius: 5px; }
QMenu::item:selected { background: $selection; color: $text; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
QPushButton#quiet { border: none; background: transparent; color: $quiet; padding: 4px 8px; }
QPushButton#quiet:hover { color: $accent; text-decoration: underline; }
QPushButton#choice { background: $surface; border: 1px solid $border_strong; border-radius: 10px;
                     text-align: left; }
QPushButton#choice:focus { border: 1px solid $muted; }
QPushButton#choice:hover { border: 1px solid $accent; }
QPushButton#choice:checked { border: 2px solid $accent; background: $accent_soft; }
QLabel#choiceTitle { font-size: 13.5pt; font-weight: 600; }
QPushButton#form { background: $surface; border: 1px solid $border_strong; border-radius: 8px;
                   padding: 5px 13px; }
QPushButton#form:hover, QPushButton#form:focus { border: 1px solid $accent; }
QPushButton#form:checked { background: $accent; border-color: $accent; color: $accent_text; }
QPushButton#form[result="right"] { background: $good; border-color: $good; color: $accent_text; }
QPushButton#form[result="missed"] { background: $surface; border: 2px solid $good; color: $good;
                                    padding: 4px 12px; }
QPushButton#form[result="wrong"] { background: $surface; border: 1px solid $bad; color: $bad;
                                   text-decoration: line-through; }
QPushButton#form[result="other"] { background: transparent; border-color: $border; color: $muted; }
QFrame#newDeckCard { background: transparent; border: 2px dashed $border_strong; border-radius: 10px; }
QFrame#newDeckCard:hover { border-color: $accent; background: $accent_soft; }
QLabel#newDeckPlus { background: $accent; color: $accent_text; border-radius: 17px;
                     font-size: 18pt; font-weight: 600; }
QLabel#deckFigure { font-size: 15pt; font-weight: 600; }
QPushButton#primary { background: $accent; color: $accent_text; border: 1px solid $accent;
                      font-weight: 600; }
QPushButton#primary:hover { background: $accent_hover; }
QPushButton#primary:disabled { background: $accent_faded; border-color: $accent_faded;
                               color: $accent_text; }
QFrame#tileCompact { background: $surface; border: 1px solid $border; border-radius: 6px; }
QLabel#tileValueCompact { font-size: 12pt; font-weight: 600; }
QTableWidget { font-size: 12pt; selection-background-color: $selection; selection-color: $text; }
QToolTip { background: $surface; color: $text; border: 1px solid $border_strong; }
""")


def stylesheet(c: Colours | None = None) -> str:
    c = c or C
    return STYLE.substitute({k: v for k, v in asdict(c).items() if isinstance(v, str)})


def palette(c: Colours) -> QPalette:
    """Fusion's palette in these colours (for the parts the style sheet leaves to it)."""
    p = QStyleFactory.create("Fusion").standardPalette()
    roles = {QPalette.Window: c.window, QPalette.WindowText: c.text, QPalette.Base: c.input,
             QPalette.AlternateBase: c.window, QPalette.Text: c.text, QPalette.Button: c.surface,
             QPalette.ButtonText: c.text, QPalette.BrightText: c.bad, QPalette.Highlight: c.accent,
             QPalette.HighlightedText: c.accent_text, QPalette.ToolTipBase: c.surface,
             QPalette.ToolTipText: c.text, QPalette.PlaceholderText: c.muted, QPalette.Link: c.link,
             QPalette.LinkVisited: c.link, QPalette.Light: c.surface, QPalette.Midlight: c.border,
             QPalette.Mid: c.border_strong, QPalette.Dark: c.border_strong, QPalette.Shadow: "#000000"}
    for role, colour in roles.items():
        p.setColor(QPalette.All, role, QColor(colour))
    for role in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        p.setColor(QPalette.Disabled, role, QColor(c.disabled))
    return p


# --- the choice --------------------------------------------------------------
def _settings() -> QSettings:
    return QSettings("Vocab", "Vocab")


def appearance() -> str:
    """'system', 'light' or 'dark' (View → Appearance)."""
    value = _settings().value("appearance", "system")
    return value if value in APPEARANCES else "system"


def system_is_dark(app: QApplication) -> bool:
    return app.styleHints().colorScheme() == Qt.ColorScheme.Dark


def set_appearance(app: QApplication, value: str) -> None:
    _settings().setValue("appearance", value)
    follow(app)


def follow(app: QApplication) -> None:
    """Apply the colours for the chosen appearance (the system's, unless chosen)."""
    choice = appearance()
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):           # Qt 6.8+: window frames follow too
        if choice == "system":
            hints.unsetColorScheme() if hasattr(hints, "unsetColorScheme") else \
                hints.setColorScheme(Qt.ColorScheme.Unknown)
        else:
            hints.setColorScheme(Qt.ColorScheme.Dark if choice == "dark" else Qt.ColorScheme.Light)
    dark = system_is_dark(app) if choice == "system" else choice == "dark"
    apply(app, DARK if dark else LIGHT)


def install(app: QApplication) -> None:
    """At start-up: apply the colours, and follow the system when it changes."""
    follow(app)
    if not app.property("vocabThemeInstalled"):
        app.setProperty("vocabThemeInstalled", True)
        app.styleHints().colorSchemeChanged.connect(lambda _scheme: _system_changed(app))


def _system_changed(app: QApplication) -> None:
    if appearance() == "system":
        dark = system_is_dark(app)
        if dark != C.dark:
            apply(app, DARK if dark else LIGHT)


# --- applying -----------------------------------------------------------------
# The colours that code writes into labels and widgets (everything else is in the
# style sheet, which is replaced as a whole). Their values must differ from each
# other in each mode, so an old value says which colour it was.
INLINE = ("text", "muted", "accent", "good", "bad", "link", "series", "young")


def colour_map(old: Colours, new: Colours) -> dict[str, str]:
    """Old hex value -> new hex value, for the colours written into widgets."""
    pairs = {getattr(old, name).lower(): getattr(new, name) for name in INLINE}
    for key, colours in old.pills.items():
        for x, y in zip(colours, new.pills[key]):
            pairs[x.lower()] = y
    return pairs


def _recolour(text: str, pairs: dict[str, str]) -> str:
    import re
    return re.sub(r"#[0-9a-fA-F]{6}", lambda m: pairs.get(m.group(0).lower(), m.group(0)), text)


def themed(text: str) -> str:
    """HTML or a style written in the light colours, in the colours in use."""
    return text if not C.dark else _recolour(text, colour_map(LIGHT, C))


def apply(app: QApplication, colours: Colours) -> None:
    """Use `colours` everywhere: the palette, the style sheet, and the colours already
    written into open windows (labels with coloured text, widgets with their own
    style), so a page keeps its state when the mode changes."""
    old = replace(C)
    for name, value in asdict(colours).items():
        setattr(C, name, value)
    app.setPalette(palette(C))
    app.setStyleSheet(stylesheet(C))
    if old == C:
        return
    pairs = colour_map(old, C)
    for top in app.topLevelWidgets():
        for widget in [top, *top.findChildren(QWidget)]:
            if widget.styleSheet():
                widget.setStyleSheet(_recolour(widget.styleSheet(), pairs))
            if isinstance(widget, QLabel) and "#" in widget.text():
                widget.setText(_recolour(widget.text(), pairs))
            QWidget.update(widget)          # item views override update()
