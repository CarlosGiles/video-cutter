"""Colores y estilos. Neutros y un único acento para lo seleccionado o accionable."""

from pathlib import Path

from PySide6.QtGui import QColor, QPalette

CHECK_ICON = (Path(__file__).parent / "check.svg").as_posix()

BACKGROUND = "#f6f6f4"
SURFACE = "#ffffff"
TEXT = "#1f1f1d"
MUTED = "#62625d"
BORDER = "#d3d3ce"
ACCENT = "#2f5d8a"
ACCENT_DARK = "#254a6e"
ERROR = "#a3312a"

STYLE = f"""
* {{ font-family: "Segoe UI", sans-serif; font-size: 10pt; color: {TEXT}; }}
QMainWindow, #page {{ background: {BACKGROUND}; }}
#panel {{ background: {SURFACE}; border-left: 1px solid {BORDER}; }}
#title {{ font-size: 12pt; font-weight: 600; }}
#hero {{ font-size: 17pt; font-weight: 600; }}
#label {{ font-weight: 600; }}
#muted {{ color: {MUTED}; }}
#error {{ color: {ERROR}; }}
#video {{ background: #000000; }}

QLineEdit {{
    background: {SURFACE}; border: 1px solid #8f8f89; border-radius: 4px;
    padding: 7px 9px; font-size: 11pt; selection-background-color: {ACCENT};
}}
QLineEdit:focus {{ border: 2px solid {ACCENT}; padding: 6px 8px; }}
QLineEdit[invalid="true"] {{ border-color: {ERROR}; }}
QLineEdit:disabled {{ color: {MUTED}; background: {BACKGROUND}; }}

QPushButton {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 4px; padding: 7px 14px;
}}
QPushButton:hover {{ background: #efefec; }}
QPushButton:pressed {{ background: #e4e4e0; }}
QPushButton:focus {{ border: 2px solid {ACCENT}; padding: 6px 13px; }}
QPushButton:disabled {{ color: #92928c; background: {BACKGROUND}; }}

QPushButton#primary {{
    background: {ACCENT}; border: 1px solid {ACCENT}; color: white; font-weight: 600; padding: 10px 18px;
}}
QPushButton#primary:hover {{ background: {ACCENT_DARK}; }}
QPushButton#primary:focus {{ border: 2px solid {TEXT}; padding: 9px 17px; }}
QPushButton#primary:disabled {{ background: #e4e4e0; border-color: #e4e4e0; color: #75756f; }}

QPushButton#mode {{ padding: 8px 4px; }}
QPushButton#mode:focus {{ padding: 7px 3px; }}
QPushButton#mode:checked {{ background: #e6edf4; border-color: {ACCENT}; font-weight: 600; }}

QProgressBar {{ background: #e4e4e0; border: none; border-radius: 3px; max-height: 6px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QCheckBox, QRadioButton {{ spacing: 8px; padding: 2px; border: 1px solid transparent; border-radius: 4px; }}
QCheckBox:focus, QRadioButton:focus {{ border-color: {ACCENT}; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 14px; height: 14px; border: 1px solid #7b7b75; background: {SURFACE};
}}
QCheckBox::indicator {{ border-radius: 3px; }}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; image: url("{CHECK_ICON}"); }}
QRadioButton::indicator:checked {{ width: 6px; height: 6px; border: 5px solid {ACCENT}; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: #92928c; }}
QToolTip {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}
"""


def palette() -> QPalette:
    """Paleta clara fija para que el tema oscuro de Windows no mezcle colores."""
    result = QPalette(QColor("#d8d8d4"), QColor(BACKGROUND))
    for role, color in (
        (QPalette.ColorRole.Window, BACKGROUND), (QPalette.ColorRole.Base, SURFACE),
        (QPalette.ColorRole.Button, SURFACE), (QPalette.ColorRole.Text, TEXT),
        (QPalette.ColorRole.WindowText, TEXT), (QPalette.ColorRole.ButtonText, TEXT),
        (QPalette.ColorRole.Highlight, ACCENT), (QPalette.ColorRole.Accent, ACCENT),
        (QPalette.ColorRole.HighlightedText, "#ffffff"), (QPalette.ColorRole.PlaceholderText, MUTED),
    ):
        result.setColor(role, QColor(color))
    return result
