"""The look of the whole application: colours, style sheet and icons.

The colours are those of LDB_Analysis, so the two programs read as one family:
white cards on a near-white page, hairlines instead of boxes, one blue accent,
and red only for problems.

    app = QApplication(sys.argv)
    theme.apply(app)              # once, before the first window
    ...
    self.ui.setupUi(self)
    theme.prepare(self)           # at the end of every window's __init__

``prepare`` covers what a style sheet cannot reach (icons, the primary
button, row heights). It also works without ``apply``, so a window can be
built in a test with no theme loaded.

Only a light theme exists. Charts and flagged cells use fixed colours that
would be unreadable on a dark background, so ``apply`` asks Qt for the light
scheme even on a desktop that runs in dark mode.
"""

import os
import re

from PyQt6.QtCore import QByteArray, QRectF, QSize, Qt
from PyQt6.QtGui import (
    QAction,
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
)

# imported by name so that PyInstaller collects the SVG library
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QPushButton,
    QStyledItemDelegate,
    QTableView,
    QToolBar,
    QWidget,
)

from respath import resource_path

# --- colours ----------------------------------------------------------------
PAGE = "#f9f9f9"  # window background
SURFACE = "#ffffff"  # cards, tables, inputs, charts
INK = "#1a1a1a"  # text
INK2 = "#5e5e5e"  # secondary text, table headings, hints
DISABLED = "#8c8c8c"
AXIS = "#b5b5b5"  # outline of inputs and buttons, line under table headings
GRID = "#e6e6e6"  # hairlines
BAND = "#f4f4f4"  # faint fill
RING = "#e1e1e1"  # outline of cards
ACCENT = "#2c639b"  # primary button, checked controls, links
ACCENT_HOVER = "#1b548d"
ACCENT_PRESS = "#07467d"
FOCUS = "#3a6ea5"  # focus outline, the series in focus
WASH = "#eef3f9"  # hover
SELECTION = "#d7e3f1"  # selected rows
CRITICAL = "#b3261e"  # problems only
CRITICAL_TINT = "#f9e9e8"
WARNING = "#d4a21c"
WARNING_TINT = "#f6ecd2"
WARNING_INK = "#7a5600"
GOOD = "#3f8c50"  # a measuring session is running
GOOD_TINT = "#e3f0e6"  # a crossdating position marked to be applied

_TOKENS = {
    name.lower(): value
    for name, value in list(globals().items())
    if name.isupper() and isinstance(value, str) and value.startswith("#")
}

FONT_PX = 13
ROW_PX = 26

# --- icons ------------------------------------------------------------------
# object name -> glyph in ikonki/theme; "ldb-*" are drawn for this program,
# the rest is Lucide (see ikonki/theme/LICENSE-lucide.txt)
GLYPHS = {
    "pushButton_new_sample": "plus",
    "pushButton_load_sample": "folder-open",
    "pushButton_save_sample": "save",
    "pushButton_settings": "settings",
    "pushButton_new_sequence": "plus",
    "pushButton_continue_sequence": "ldb-continue",
    "pushButton_delete_sequence": "trash",
    "pushButton_cor_selected": "ldb-crossdate",
    "pushButton_mean_selected": "ldb-mean",
    "g_addDefPol": "plus",
    "g_delDefPol": "minus",
    "g_firstDefPol": "arrow-up-to-line",
    "g_upDefPol": "arrow-up",
    "g_downDefPol": "arrow-down",
    "g_lastDefPol": "arrow-down-to-line",
    "ring_add": "plus",
    "ring_delete": "trash",
    "ring_divide": "ldb-divide",
    "ring_join": "ldb-join",
}
# the one action a window exists for; Enter triggers it
PRIMARY = {"pushButton_ok"}
DANGER = {
    "pushButton_delete_sequence",
    "pushButton_clean",
    "g_delDefPol",
    "ring_delete",
}
# actions of matplotlib's chart toolbar, by their text
_CHART_GLYPHS = {
    "Home": "ldb-view-all",
    "Back": "ldb-back",
    "Forward": "ldb-forward",
    "Pan": "ldb-pan",
    "Zoom": "ldb-zoom",
    "Save": "save",
}
# matplotlib's own dialogs for margins and line styles: they edit the figure
# behind the program's back and are undone by the next redraw
_CHART_HIDDEN = {"Subplots", "Customize"}
# fonts Designer wrote into the .ui files; the interface uses the system font
_HARD_CODED_FONTS = {"Arial", "Arial [Mono]", "Arial[Mono]", "Sans Serif"}


def _icon_dir():
    return resource_path("ikonki/theme")


def _glyph(name, color):
    with open(os.path.join(_icon_dir(), name + ".svg"), encoding="utf-8") as fh:
        return QByteArray(fh.read().replace("currentColor", color).encode())


def icon(name, color=INK, size=18):
    """Glyph `name` in `color`, with a greyed disabled state, sharp up to 3x."""
    out = QIcon()
    for mode, tint in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, AXIS)):
        renderer = QSvgRenderer(_glyph(name, tint))
        for ratio in (1, 2, 3):
            pix = QPixmap(size * ratio, size * ratio)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            renderer.render(painter, QRectF(0, 0, size * ratio, size * ratio))
            painter.end()
            pix.setDevicePixelRatio(ratio)
            out.addPixmap(pix, mode)
    return out


# --- application-wide -------------------------------------------------------
def palette():
    pal, role = QPalette(), QPalette.ColorRole
    for key, color in (
        (role.Window, PAGE),
        (role.WindowText, INK),
        (role.Base, SURFACE),
        (role.AlternateBase, BAND),
        (role.Text, INK),
        (role.Button, SURFACE),
        (role.ButtonText, INK),
        (role.ToolTipBase, SURFACE),
        (role.ToolTipText, INK),
        (role.PlaceholderText, DISABLED),
        (role.Highlight, SELECTION),
        (role.HighlightedText, INK),
        (role.Link, ACCENT),
        (role.Mid, GRID),
        (role.Dark, AXIS),
        (role.Light, SURFACE),
    ):
        pal.setColor(key, QColor(color))
    for key in (role.WindowText, role.Text, role.ButtonText, role.HighlightedText):
        pal.setColor(QPalette.ColorGroup.Disabled, key, QColor(DISABLED))
    return pal


def style_sheet():
    values = dict(_TOKENS)
    folder = _icon_dir().replace("\\", "/")
    values["check"] = f"{folder}/qss-check-on-accent.svg"
    values["down"] = f"{folder}/qss-chevron-down-muted.svg"
    values["up"] = f"{folder}/qss-chevron-up-muted.svg"
    return re.sub(r"@(\w+)", lambda m: values[m.group(1)], _QSS)


def apply(app):
    """Theme `app`. Call once, before the first window is built."""
    import plotstyle  # it takes its colours from this module

    plotstyle.use()
    hints = app.styleHints()
    if hasattr(hints, "setColorScheme"):  # Qt 6.8+
        hints.setColorScheme(Qt.ColorScheme.Light)
    app.setStyle("Fusion")
    app.setPalette(palette())
    app.setStyleSheet(style_sheet())


# --- per window -------------------------------------------------------------
def base_font():
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    font.setPixelSize(FONT_PX)
    return font


def tabular(font):
    """`font` with digits of equal width, so columns of numbers line up."""
    out = QFont(font)
    if hasattr(QFont, "Tag"):  # Qt 6.7+
        out.setFeature(QFont.Tag("tnum"), 1)
    return out


class HairlineDelegate(QStyledItemDelegate):
    """A line under every row and none between columns."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        painter.save()
        painter.setPen(QPen(QColor(GRID), 1))
        painter.drawLine(option.rect.bottomLeft(), option.rect.bottomRight())
        painter.restore()


def set_role(widget, **roles):
    """Set style properties on `widget` and refresh its look. Known roles:
    primary, danger, tool (icon-only button), muted (label), heading (label),
    warn (label), card (frame)."""
    for name, value in roles.items():
        widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def style_table(table):
    """Row height, hairlines and even digits for one table."""
    table.setFont(tabular(base_font()))
    table.setShowGrid(False)
    table.setAlternatingRowColors(False)
    table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    table.horizontalHeader().setDefaultAlignment(
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    table.verticalHeader().setMinimumSectionSize(20)
    table.verticalHeader().setDefaultSectionSize(ROW_PX)
    if type(table.itemDelegate()) is QStyledItemDelegate:
        table.setItemDelegate(HairlineDelegate(table))


def stretch_last(table):
    """Let the last column fill the table. To be called again after the
    columns were resized: Qt then leaves the last one at its new width."""
    header = table.horizontalHeader()
    if header.count() == 1:
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        return
    header.setStretchLastSection(False)
    header.setStretchLastSection(True)


def prepare(win):
    """Apply to `win` and its children what the style sheet cannot do."""
    font = base_font()
    for widget in [win, *win.findChildren(QWidget)]:
        if widget.font().family() in _HARD_CODED_FONTS:
            widget.setFont(font)

    for obj in [*win.findChildren(QAction), *win.findChildren(QAbstractButton)]:
        glyph = GLYPHS.get(obj.objectName())
        if glyph is None:
            continue
        obj.setIcon(icon(glyph))
        if isinstance(obj, QPushButton) and not obj.text():
            obj.setIconSize(QSize(18, 18))
            set_role(obj, tool=True)

    buttons = win.findChildren(QPushButton)
    default = None
    for button in buttons:
        name = button.objectName()
        if name in DANGER:
            set_role(button, danger=True)
        if name in PRIMARY and button.text():
            set_role(button, primary=True)
            default = default or button
    # Enter must press the button that has the focus, and the primary one from
    # anywhere else. autoDefault does the first; without a primary button it
    # would make Qt press whichever button it finds first, so it goes off.
    for button in buttons:
        button.setAutoDefault(default is not None)
    if default is not None:
        default.setDefault(True)

    for bar in win.findChildren(QToolBar):
        bar.setIconSize(QSize(20, 20))
        if bar.metaObject().className().startswith("NavigationToolbar"):
            _style_chart_toolbar(bar)
    for table in win.findChildren(QTableView):
        style_table(table)


def _style_chart_toolbar(bar):
    bar.setIconSize(QSize(18, 18))
    for action in bar.actions():
        if action.text() in _CHART_HIDDEN:
            action.setVisible(False)
        elif action.text() in _CHART_GLYPHS:
            action.setIcon(icon(_CHART_GLYPHS[action.text()]))


def muted(label: QLabel):
    """Turn `label` into a hint: secondary colour, no italics."""
    font = label.font()
    font.setItalic(False)
    label.setFont(font)
    set_role(label, muted=True)


_QSS = """
QWidget { font-size: 13px; }
QDialog, QMainWindow { background: @page; }
QToolTip { background: @surface; color: @ink; border: 1px solid @axis; padding: 5px 7px; }

QLabel[muted="true"] { color: @ink2; }
QLabel[heading="true"] { font-size: 16px; font-weight: 600; }
QLabel[warn="true"] { background: @warning_tint; border-left: 3px solid @warning; padding: 6px 12px; }
QFrame[card="true"] { background: @surface; border: 1px solid @ring; border-radius: 6px; }

QPushButton { background: @surface; color: @ink; border: 1px solid @axis; border-radius: 4px;
  min-height: 18px; padding: 4px 12px; }
QPushButton:hover { border-color: @ink2; }
QPushButton:pressed { background: @wash; border-color: @focus; }
QPushButton:checked { background: @wash; border-color: @focus; font-weight: 600; }
QPushButton:focus { border: 2px solid @focus; padding: 3px 11px; }
QPushButton:disabled { background: @page; color: @disabled; border-color: @grid; }
QPushButton[primary="true"] { background: @accent; color: @surface; border-color: @accent; font-weight: 600; }
QPushButton[primary="true"]:hover { background: @accent_hover; border-color: @accent_hover; }
QPushButton[primary="true"]:pressed { background: @accent_press; }
QPushButton[primary="true"]:focus { border: 2px solid @ink; }
QPushButton[primary="true"]:disabled { background: @band; color: @disabled; border-color: @grid; }
QPushButton[danger="true"]:hover { background: @critical_tint; border-color: @critical; }
QPushButton[tool="true"] { background: transparent; border: 1px solid transparent; padding: 0; min-height: 0; }
QPushButton[tool="true"]:hover { background: @wash; border-color: @selection; }
QPushButton[tool="true"]:pressed { background: @selection; }
QPushButton[tool="true"]:focus { border: 1px solid @focus; }
QPushButton[tool="true"][danger="true"]:hover { background: @critical_tint; border-color: @critical; }

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit, QPlainTextEdit, QTextBrowser {
  background: @surface; color: @ink; border: 1px solid @axis; border-radius: 4px;
  selection-background-color: @accent; selection-color: @surface; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { min-height: 20px; padding: 2px 6px; }
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover { border-color: @ink2; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border: 2px solid @focus; padding: 1px 5px; }
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {
  background: @page; color: @disabled; border-color: @grid; }
QTableView QLineEdit { min-height: 0; padding: 0 4px; border-radius: 0; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: url(@down); width: 14px; height: 14px; }
QComboBox QAbstractItemView { background: @surface; border: 1px solid @axis;
  selection-background-color: @selection; selection-color: @ink; }
QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button { border: none; width: 18px; }
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow { image: url(@up); width: 11px; height: 11px; }
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow { image: url(@down); width: 11px; height: 11px; }

QCheckBox, QRadioButton { spacing: 6px; }
QCheckBox::indicator, QAbstractItemView::indicator { width: 14px; height: 14px; border: 1px solid @axis;
  border-radius: 3px; background: @surface; }
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked { background: @accent; border-color: @accent; image: url(@check); }
QCheckBox::indicator:focus { border: 2px solid @focus; }
QCheckBox::indicator:disabled { background: @page; border-color: @grid; }
QCheckBox::indicator:checked:disabled { background: @axis; border-color: @axis; }
QRadioButton::indicator { width: 14px; height: 14px; border: 1px solid @axis; border-radius: 8px; background: @surface; }
QRadioButton::indicator:checked { border: 5px solid @accent; width: 6px; height: 6px; background: @surface; }
QRadioButton::indicator:disabled { background: @page; border-color: @grid; }

QGroupBox { background: @surface; border: 1px solid @ring; border-radius: 6px; margin-top: 0;
  padding: 28px 8px 8px 8px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: border; subcontrol-position: top left; left: 12px; top: 9px; color: @ink; }
QGroupBox[title=""] { padding-top: 8px; }
QGroupBox QGroupBox { border: none; border-top: 1px solid @grid; border-radius: 0; background: transparent; }
QGroupBox QGroupBox::title { left: 0; }

QTableView, QListView, QTreeView { background: @surface; alternate-background-color: @band; color: @ink;
  border: 1px solid @ring; border-radius: 4px; gridline-color: @grid;
  selection-background-color: @selection; selection-color: @ink; outline: 0; }
QListView::item { padding: 3px 6px; }
QListView::item:hover { background: @wash; color: @ink; }
QListView::item:selected { background: @selection; color: @ink; }
QHeaderView { background: @surface; border: none; }
QHeaderView::section { background: @surface; color: @ink2; border: none; border-bottom: 1px solid @axis;
  padding: 6px 4px; font-size: 12px; font-weight: 600; }
QHeaderView::up-arrow, QHeaderView::down-arrow { subcontrol-position: top center; top: 2px; width: 8px; height: 6px; }
QHeaderView::section:vertical { color: @disabled; font-weight: 400; border-bottom: 1px solid @grid; padding: 0 6px; }
QTableCornerButton::section { background: @surface; border: none; border-bottom: 1px solid @axis; }

QToolBar { background: @surface; border: none; spacing: 2px; padding: 4px; }
QToolBar::separator:vertical { height: 1px; background: @grid; margin: 5px 4px; }
QToolBar::separator:horizontal { width: 1px; background: @grid; margin: 4px 5px; }
QToolButton { background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 4px; }
QToolButton:hover { background: @wash; border-color: @selection; }
QToolButton:pressed, QToolButton:checked { background: @selection; }
QToolButton:focus { border: 1px solid @focus; }

QMenu { background: @surface; border: 1px solid @axis; padding: 4px; }
QMenu::item { padding: 5px 24px 5px 12px; border-radius: 3px; }
QMenu::item:selected { background: @wash; color: @ink; }
QMenu::item:disabled { color: @disabled; }
QMenu::separator { height: 1px; background: @grid; margin: 4px 8px; }
QStatusBar { background: @surface; color: @ink2; border-top: 1px solid @ring; }
QStatusBar::item { border: none; }

QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 0; }
QScrollBar::handle { background: @axis; border-radius: 4px; margin: 2px; }
QScrollBar::handle:vertical { min-height: 28px; }
QScrollBar::handle:horizontal { min-width: 28px; }
QScrollBar::handle:hover { background: @disabled; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QScrollArea { border: none; }
QAbstractScrollArea::corner { background: @surface; border: none; }
QSplitter::handle { background: transparent; }

QSlider::groove:horizontal { height: 4px; background: @grid; border-radius: 2px; }
QSlider::sub-page:horizontal { background: @accent; border-radius: 2px; }
QSlider::handle:horizontal { width: 14px; height: 14px; margin: -6px 0; border-radius: 8px; background: @surface; border: 1px solid @axis; }
QSlider::handle:horizontal:focus { border: 2px solid @focus; }

QTableView#tableWidget_attr QHeaderView::section:vertical { color: @ink2; font-size: 13px; }

/* the measuring panel, read at arm's length; the state is also told by an
   icon and by words */
QFrame#frame_state { background: @band; border: 1px solid @axis; border-radius: 4px; }
QFrame#frame_state[state="no_counter"] { background: @warning_tint; border-color: @warning; }
QFrame#frame_state[state="measuring"] { background: @good; border-color: @good; }
QFrame#frame_state[state="lost"] { background: @critical; border-color: @critical; }
QLabel#label_state { font-size: 20px; font-weight: 700; color: @ink; }
QLabel#label_state[state="measuring"], QLabel#label_state[state="lost"] { color: @surface; }
QFrame#frame_state[state="position"] { background: @warning_tint; border-color: @warning; }
QLabel#label_unit { font-size: 22px; padding-bottom: 7px; }
QLabel#label_width { font-size: 54px; font-weight: 700; }
QLabel#label_ring { font-size: 24px; font-weight: 600; }
QLabel#label_year { font-size: 24px; color: @ink2; }
QLabel#label_width:disabled, QLabel#label_ring:disabled, QLabel#label_year:disabled { color: @axis; }
QPushButton#pushButton_read_measure { font-size: 18px; }
QPushButton#pushButton_reconnect, QPushButton#pushButton_position { font-size: 16px; }
QLabel#label_edges, QLabel#label_inner, QLabel#label_outer { font-weight: 600; font-size: 13px; }
QLabel#label_compare_info { padding: 5px 10px; }
QTextEdit#textEdit_meas { border-color: @ring; font-size: 14px; }
"""
