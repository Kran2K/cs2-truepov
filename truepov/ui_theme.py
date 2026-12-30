from __future__ import annotations

from contextlib import contextmanager
from typing import Callable, Iterator

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QProxyStyle,
    QPushButton,
    QSlider,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from truepov.win32 import _sync_interactive_cursor

# Shared dark-surface palette tokens
BG_BASE = "#15171a"
BG_CHROME = "#1a1e24"
BG_CARD = "#1b1f25"
BG_INSET = "#14171c"
BG_INPUT = "#16191e"
BG_ELEVATED = "#1f2329"
BG_ELEVATED_HOVER = "#282d35"

BORDER_SUBTLE = "#262c35"
BORDER_CARD = "#272d37"
BORDER_INPUT = "#2e343f"
BORDER_CONTROL = "#303640"
BORDER_HOVER = "#487bb0"
BORDER_FOCUS = "#8cc4ff"

ACCENT = "#335d8a"
ACCENT_BORDER = "#487bb0"
ACCENT_HOVER = "#3d6da1"
ACCENT_PRESSED = "#284a6e"

TEXT_PRIMARY = "#dcdfe4"
TEXT_STRONG = "#eef2f7"
TEXT_SECONDARY = "#b8c2d0"
TEXT_LABEL = "#9aa4b2"
TEXT_MUTED = "#8c96a6"
TEXT_DIM = "#6d7785"
TEXT_DISABLED = "#58606d"

DANGER_BG = "#4a2226"
DANGER_BG_HOVER = "#5c292e"
DANGER_BG_PRESSED = "#3d1c1f"
DANGER_BORDER = "#8a3a42"
DANGER_BORDER_HOVER = "#a6464f"
DANGER_TEXT = "#ffd6da"

STATUS_OK = "#4cc38a"
STATUS_WARN = "#e5a95c"
STATUS_ERROR = "#d87070"

TOOLTIP_CSS = f"""
QToolTip {{
    background-color: {BG_CARD};
    color: {TEXT_STRONG};
    border: 1px solid #3a4250;
    border-radius: 4px;
    padding: 4px 7px;
    font-family: "Segoe UI", sans-serif;
    font-size: 11px;
}}
"""

SCROLLBAR_CSS = f"""
QScrollBar:vertical {{
    background: {BG_BASE};
    width: 7px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER_CONTROL};
    border-radius: 3px;
    min-height: 20px;
}}
QScrollBar::handle:vertical:hover {{
    background: #444d5c;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
    height: 0px;
}}
QScrollBar:horizontal {{
    background: {BG_BASE};
    height: 7px;
    margin: 0px;
}}
QScrollBar::handle:horizontal {{
    background: {BORDER_CONTROL};
    border-radius: 3px;
    min-width: 20px;
}}
QScrollBar::handle:horizontal:hover {{
    background: #444d5c;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{
    background: transparent;
    width: 0px;
}}
"""


def build_launcher_qss() -> str:
    return (
        f"""
        QWidget {{ background: {BG_BASE}; color: {TEXT_PRIMARY}; font-family: "Segoe UI", sans-serif; font-size: 12px; }}
        QPushButton {{
            background: {ACCENT}; border: 1px solid {ACCENT_BORDER}; border-radius: 4px;
            padding: 6px 12px; font-weight: 600; color: #f0f4f8;
        }}
        QPushButton:hover {{ background: {ACCENT_HOVER}; }}
        QPushButton:pressed {{ background: {ACCENT_PRESSED}; }}
        QPushButton:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton:disabled {{ background: #1f2a36; border-color: #293644; color: #5f6c7a; }}
        QPushButton.sec {{ background: {BG_ELEVATED}; border: 1px solid {BORDER_CONTROL}; color: {TEXT_PRIMARY}; font-weight: normal; }}
        QPushButton.sec:hover {{ background: {BG_ELEVATED_HOVER}; border-color: {BORDER_HOVER}; }}
        QPushButton.sec:pressed {{ background: #171a1f; }}
        QPushButton.sec:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton.sec[active="true"] {{ background: #263d57; border-color: {BORDER_HOVER}; color: #f0f4f8; }}
        QPushButton.sec:disabled {{ background: #1a1d22; color: #5b626e; border-color: #262a31; }}
        QLineEdit {{ background: {BG_INPUT}; border: 1px solid {BORDER_INPUT}; border-radius: 4px; padding: 4px 8px; color: {TEXT_PRIMARY}; }}
        QLineEdit:hover {{ border-color: #3f4857; }}
        QLineEdit:focus {{ border-color: {BORDER_FOCUS}; }}
        QComboBox#langCombo {{
            background: #181b21; border: 1px solid {BORDER_CARD}; border-radius: 4px;
            color: {TEXT_LABEL}; font-size: 11px; padding: 1px 20px 1px 7px; min-height: 18px;
        }}
        QComboBox#langCombo:hover {{ border-color: {BORDER_HOVER}; color: {TEXT_PRIMARY}; }}
        QComboBox#langCombo:focus {{ border-color: {BORDER_FOCUS}; color: {TEXT_PRIMARY}; }}
        QComboBox#langCombo::drop-down {{ border: none; width: 16px; }}
        QComboBox#langCombo QAbstractItemView {{
            background: #1a1d22; border: 1px solid {BORDER_CONTROL}; color: {TEXT_PRIMARY};
            selection-background-color: {ACCENT}; selection-color: #f0f4f8; outline: 0;
        }}
        QFrame#updateBanner {{ background: #1b2a3a; border: 1px solid #35587c; border-radius: 6px; }}
        QFrame#updateBanner QLabel {{ background: transparent; border: none; color: #dbe8f5; font-size: 11px; font-weight: 600; }}
        QPushButton#updateDownloadBtn {{
            background: {ACCENT}; border: 1px solid {ACCENT_BORDER}; border-radius: 4px;
            padding: 3px 10px; font-size: 11px; font-weight: 600; color: #f0f4f8;
        }}
        QPushButton#updateDownloadBtn:hover {{ background: {ACCENT_HOVER}; }}
        QPushButton#updateDownloadBtn:pressed {{ background: {ACCENT_PRESSED}; }}
        QPushButton#updateDownloadBtn:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton#updateDismissBtn {{
            background: transparent; border: none; border-radius: 4px; color: #8fa6bf;
            padding: 0px; font-size: 14px; font-weight: 600;
        }}
        QPushButton#updateDismissBtn:hover {{ background: #293e54; color: #eef5fc; }}
        QPushButton#updateDismissBtn:pressed {{ background: #1f3042; color: #ffffff; }}
        QPushButton#updateDismissBtn:focus {{ color: #ffffff; border: 1px solid {BORDER_FOCUS}; border-radius: 4px; }}
    """
        + TOOLTIP_CSS
        + SCROLLBAR_CSS
    )


def build_settings_base_qss() -> str:
    return (
        f"""
        QWidget#settingsRoot {{
            background-color: {BG_BASE};
            border: 1px solid #2c313a;
        }}
        QScrollArea#settingsBodyScroll,
        QScrollArea#settingsBodyScroll > QWidget > QWidget,
        QWidget#settingsBodyWrap {{
            background-color: {BG_BASE};
            border: none;
        }}
        QFrame#headerBar {{
            background-color: {BG_CHROME};
            border: none;
            border-bottom: 1px solid {BORDER_SUBTLE};
        }}
        QFrame#statusPill {{
            background-color: rgba(255, 255, 255, 0.04);
            border: none;
            border-radius: 9px;
        }}
        QFrame#footerBar {{
            background-color: {BG_CHROME};
            border: none;
            border-top: 1px solid {BORDER_SUBTLE};
        }}
        QFrame[class="card"] {{
            background-color: {BG_CARD};
            border: 1px solid {BORDER_CARD};
            border-radius: 6px;
        }}
        QFrame[class="tabBar"] {{
            background-color: #111317;
            border: 1px solid #252a33;
            border-radius: 6px;
        }}
        QFrame#webUrlBox {{
            background-color: {BG_INSET};
            border: 1px solid #2b313c;
            border-radius: 4px;
        }}
        QFrame#webUrlBox:hover {{ border-color: {BORDER_HOVER}; }}
        QFrame#webUrlBox[focused="true"] {{ border-color: {BORDER_FOCUS}; }}
        QWidget[class="vSep"], QWidget[class="hSep"] {{
            background-color: {BORDER_SUBTLE};
        }}
        QLabel[class="statusPill"] {{
            background: rgba(255, 255, 255, 0.04);
            border: none;
            border-radius: 9px;
            padding: 1px 8px;
            color: {TEXT_MUTED};
            font-size: 10.5px;
            font-weight: 600;
        }}
        QLabel[class="statusPill"][kind="idle"] {{ font-weight: 500; }}
        QLabel[class="statusPill"][kind="live"] {{
            background: rgba(72, 123, 176, 0.22);
            color: #b8d2ef;
        }}
        QLabel[class="statusPill"][kind="feedback"] {{
            background: rgba(240, 179, 106, 0.14);
            color: #f0b36a;
        }}
        QLabel, QCheckBox {{
            background: transparent;
            color: {TEXT_PRIMARY};
            font-family: "Segoe UI", sans-serif;
            font-size: 12px;
        }}
        QLabel:disabled, QCheckBox:disabled {{ color: {TEXT_DISABLED}; }}
        QLabel[class="paneHdr"] {{
            font-size: 10px;
            font-weight: 700;
            color: #7d8797;
            letter-spacing: 0.5px;
        }}
        QLabel[class="cardTitle"] {{
            font-size: 11px;
            font-weight: 600;
            color: #9aa4b2;
        }}
        QLabel[class="hint"] {{
            font-size: 10.5px;
            color: {TEXT_DIM};
        }}
        QLabel[class="hint"]:disabled {{ color: #4e5561; }}
        QLabel[class="valLbl"] {{
            font-size: 11px;
            color: {TEXT_SECONDARY};
            font-weight: 600;
            padding-right: 3px;
        }}
        QLabel[class="valLbl"]:disabled {{ color: {TEXT_DISABLED}; }}
        QSlider::groove:horizontal {{ height: 4px; background: #2a2e35; border-radius: 2px; }}
        QSlider::sub-page:horizontal {{ height: 4px; background: #3b6998; border-radius: 2px; }}
        QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -4px 0; border-radius: 6px; background: #d4dbe4; }}
        QSlider::handle:horizontal:hover {{ background: #ffffff; border: 1px solid #6ba6e0; }}
        QSlider::handle:horizontal:pressed {{ background: #9bc4ee; }}
        QSlider::handle:horizontal:disabled {{ background: #4a505b; }}
        QSlider::sub-page:horizontal:disabled {{ background: #262b33; }}
        QSlider[muted="true"]::sub-page:horizontal {{ background: #2a313c; }}
        QSlider[muted="true"]::handle:horizontal {{ background: #7f8998; }}
        QSlider[muted="true"]::handle:horizontal:hover {{ background: #d4dbe4; border: 1px solid #6ba6e0; }}
        QSlider:focus {{ border: none; outline: none; }}
        QSlider::handle:horizontal:focus {{ border: 1px solid {BORDER_FOCUS}; background: #eaf2fb; }}
        QPushButton {{
            background: {BG_ELEVATED}; border: 1px solid {BORDER_CONTROL}; border-radius: 4px;
            padding: 4px 10px; font-family: "Segoe UI", sans-serif; font-size: 12px; font-weight: 500; color: {TEXT_PRIMARY};
        }}
        QPushButton:hover {{ background: {BG_ELEVATED_HOVER}; border-color: {BORDER_HOVER}; }}
        QPushButton:pressed {{ background: {BG_INPUT}; border-color: #699dd1; }}
        QPushButton:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton:disabled {{ background: #181b20; color: #5b626e; border-color: #252932; }}
        QPushButton#headerCloseBtn {{
            background: transparent; border: none; border-radius: 4px;
            color: {TEXT_MUTED}; font-size: 14px; font-weight: 600; padding: 0px;
        }}
        QPushButton#headerCloseBtn:hover {{ background: #3a2326; color: #f4d8da; }}
        QPushButton#headerCloseBtn:pressed {{ background: #4d2c30; color: #ffffff; }}
        QPushButton#headerCloseBtn:focus {{ border: 1px solid {BORDER_FOCUS}; }}
        QPushButton[class="primary"] {{
            background: {ACCENT}; border: 1px solid {ACCENT_BORDER}; border-radius: 4px;
            padding: 5px 14px; font-weight: 600; color: #f0f4f8;
        }}
        QPushButton[class="primary"]:hover {{ background: {ACCENT_HOVER}; }}
        QPushButton[class="primary"]:pressed {{ background: {ACCENT_PRESSED}; }}
        QPushButton[class="primary"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="primary"]:disabled {{ background: #1f2a36; border-color: #293644; color: #5f6c7a; }}
        QPushButton[class="primaryCompact"] {{
            background: {ACCENT}; border: 1px solid {ACCENT_BORDER}; border-radius: 4px;
            padding: 0px 10px; font-size: 11px; font-weight: 600; color: #f0f4f8;
        }}
        QPushButton[class="primaryCompact"]:hover {{ background: {ACCENT_HOVER}; }}
        QPushButton[class="primaryCompact"]:pressed {{ background: {ACCENT_PRESSED}; }}
        QPushButton[class="primaryCompact"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="primaryCompact"]:disabled {{
            background: #181b20; border-color: #252932; color: #5b626e; font-weight: 500;
        }}
        QPushButton[class="modeBtn"] {{
            background: {BG_INPUT}; border: 1px solid {BORDER_INPUT}; border-radius: 4px;
            color: {TEXT_SECONDARY}; font-weight: 500; padding: 3px 9px; font-size: 11.5px;
        }}
        QPushButton[class="modeBtn"]:hover {{ background: #232830; border-color: {BORDER_HOVER}; color: #f0f4f8; }}
        QPushButton[class="modeBtn"]:pressed {{ background: #121519; }}
        QPushButton[class="modeBtn"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="modeBtn"][active="true"] {{
            background: {ACCENT}; border-color: {ACCENT_BORDER}; color: #f0f4f8; font-weight: 600;
        }}
        QPushButton[class="modeBtn"][active="true"]:hover {{ background: {ACCENT_HOVER}; }}
        QPushButton[class="modeBtn"][active="true"]:pressed {{ background: {ACCENT_PRESSED}; }}
        QPushButton[class="modeBtn"]:disabled,
        QPushButton[class="modeBtn"][active="true"]:disabled {{
            background: #16181c; color: #5b626e; border-color: #232730;
        }}
        QPushButton[class="navBtn"] {{
            background: {BG_INPUT}; border: 1px solid {BORDER_INPUT}; border-radius: 4px;
            padding: 5px 8px; color: {TEXT_PRIMARY}; font-family: "Segoe UI", sans-serif;
            font-size: 11.5px; font-weight: 600;
        }}
        QPushButton[class="navBtn"]:hover {{ background: #232832; border-color: {BORDER_HOVER}; color: #f2f6fb; }}
        QPushButton[class="navBtn"]:pressed {{ background: #121519; border-color: #699dd1; }}
        QPushButton[class="navBtn"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="navBtn"]:disabled {{ background: #16181c; color: #525965; border-color: #22262e; }}
        QPushButton[class="stepBtn"] {{
            background: {BG_INPUT}; border: 1px solid {BORDER_INPUT}; border-radius: 4px;
            color: {TEXT_PRIMARY}; font-size: 12px; font-weight: 700; padding: 0px;
        }}
        QPushButton[class="stepBtn"]:hover {{ background: #232830; border-color: {BORDER_HOVER}; color: #f4f7fb; }}
        QPushButton[class="stepBtn"]:pressed {{ background: #121519; }}
        QPushButton[class="stepBtn"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="stepBtn"]:disabled {{ background: #16181c; color: #4c535e; border-color: #22262e; }}
        QPushButton[class="mixerReset"] {{
            background: {BG_INPUT}; border: 1px solid {BORDER_INPUT}; border-radius: 4px;
            color: {TEXT_SECONDARY}; padding: 1px 8px; font-size: 10.5px;
        }}
        QPushButton[class="mixerReset"]:hover {{ background: #232830; border-color: {BORDER_HOVER}; color: #f0f4f8; }}
        QPushButton[class="mixerReset"]:pressed {{ background: #121519; }}
        QPushButton[class="mixerReset"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="mixerReset"]:disabled {{ background: #16181c; color: #4c535e; border-color: #22262e; }}
        QPushButton[class="mixerBtn"] {{
            background: {BG_ELEVATED}; border: 1px solid {BORDER_CONTROL}; border-radius: 3px;
            color: #7c8594; font-size: 10px; font-weight: 600; padding: 0px;
        }}
        QPushButton[class="mixerBtn"]:hover {{ background: {BG_ELEVATED_HOVER}; border-color: {BORDER_HOVER}; color: {TEXT_PRIMARY}; }}
        QPushButton[class="mixerBtn"]:pressed {{ background: {BG_INPUT}; }}
        QPushButton[class="mixerBtn"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="mixerBtn"]:disabled {{ background: #16181c; border-color: #22262e; color: #464d58; }}
        QPushButton[class="mixerBtn"][muteActive="true"] {{
            background: #9e343b; border-color: #d45b63; color: #ffffff; font-weight: 700;
        }}
        QPushButton[class="mixerBtn"][muteActive="true"]:hover {{ background: #b43c44; }}
        QPushButton[class="mixerBtn"][muteActive="true"]:pressed {{ background: #7f292f; }}
        QPushButton[class="mixerBtn"][muteActive="true"]:disabled {{
            background: #482326; border-color: #633136; color: #9c7b7e;
        }}
        QPushButton[class="mixerBtn"][soloActive="true"] {{
            background: #a87b22; border-color: #e0b048; color: #ffffff; font-weight: 700;
        }}
        QPushButton[class="mixerBtn"][soloActive="true"]:hover {{ background: #bf8d28; }}
        QPushButton[class="mixerBtn"][soloActive="true"]:pressed {{ background: #8a641b; }}
        QPushButton[class="mixerBtn"][soloActive="true"]:disabled {{
            background: #4c3b1b; border-color: #685226; color: #9e8d6a;
        }}
        QPushButton[class="confirmAction"] {{
            background: {BG_INPUT}; border: 1px solid {BORDER_INPUT}; color: {TEXT_SECONDARY}; font-weight: 500; padding: 5px 10px;
        }}
        QPushButton[class="confirmAction"]:hover {{ background: #232830; border-color: {BORDER_HOVER}; color: #f0f4f8; }}
        QPushButton[class="confirmAction"]:pressed {{ background: #121519; }}
        QPushButton[class="confirmAction"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="confirmDanger"] {{
            background: {BG_ELEVATED}; border: 1px solid {BORDER_CONTROL}; color: {TEXT_PRIMARY}; font-weight: 500; padding: 5px 10px;
        }}
        QPushButton[class="confirmDanger"]:hover {{ background: #3a2326; border-color: #64383d; color: #f4d8da; }}
        QPushButton[class="confirmDanger"]:pressed {{ background: #2c1a1c; }}
        QPushButton[class="confirmDanger"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[armed="true"] {{
            background: {DANGER_BG}; border: 1px solid {DANGER_BORDER}; color: {DANGER_TEXT}; font-weight: 600; padding: 5px 10px;
        }}
        QPushButton[armed="true"]:hover {{ background: {DANGER_BG_HOVER}; border-color: {DANGER_BORDER_HOVER}; color: #ffffff; }}
        QPushButton[armed="true"]:pressed {{ background: {DANGER_BG_PRESSED}; }}
        QPushButton[armed="true"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="tabBtn"] {{
            background: transparent; border: none; border-radius: 4px;
            padding: 4px 8px; font-size: 11.5px; font-weight: 600; color: {TEXT_MUTED};
        }}
        QPushButton[class="tabBtn"]:hover {{ color: {TEXT_PRIMARY}; background: #1d2229; }}
        QPushButton[class="tabBtn"]:pressed {{ background: #242b34; }}
        QPushButton[class="tabBtn"]:focus {{ border: 1px solid {BORDER_FOCUS}; }}
        QPushButton[class="tabBtn"][active="true"] {{
            background: #2c4f75; border: 1px solid #4372a3; color: #f4f7fb;
        }}
        QPushButton[class="segBtn"] {{
            background: {BG_INPUT}; border: 1px solid #2b303a; border-radius: 4px;
            padding: 3px 8px; font-size: 11px; font-weight: 500; color: #9aa4b2;
        }}
        QPushButton[class="segBtn"]:hover {{ background: #21262e; border-color: {BORDER_HOVER}; color: #e4e8ee; }}
        QPushButton[class="segBtn"]:pressed {{ background: #121519; }}
        QPushButton[class="segBtn"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="segBtn"][active="true"] {{
            background: {ACCENT}; border: 1px solid {ACCENT_BORDER}; color: #f4f7fb; font-weight: 600;
        }}
        QPushButton[class="segBtn"][soloOverride="true"] {{
            background: #223244; border: 1px solid #35506d; color: #b8c8da; font-weight: 600;
        }}
        QPushButton[class="segBtn"][soloOverride="true"]:hover {{ background: #2a3e54; }}
        QPushButton[class="segBtn"][soloOverride="true"]:pressed {{ background: #1b2836; }}
        QPushButton[class="segBtn"]:disabled {{
            background: {BG_INPUT}; border-color: #22262e; color: #525965;
        }}
        QPushButton[class="segBtn"][active="true"]:disabled {{
            background: #203144; border-color: #2f4966; color: #70869e;
        }}
        QPushButton[class="keybtn"] {{
            background: {BG_INPUT}; border: 1px solid {BORDER_CONTROL}; color: #e4e8ee; font-weight: 600;
            padding: 3px 8px; min-width: 72px;
        }}
        QPushButton[class="keybtn"]:hover {{ background: #252b34; border-color: {BORDER_HOVER}; }}
        QPushButton[class="keybtn"]:pressed {{ background: #121519; }}
        QPushButton[class="keybtn"]:focus {{ border-color: {BORDER_FOCUS}; }}
        QPushButton[class="keybtn"][capturing="true"] {{
            background: #223850; border: 1px solid #6aa8e8; color: #ffffff;
        }}
        QCheckBox {{ spacing: 6px; }}
        QComboBox {{
            background: {BG_INPUT}; border: 1px solid #2e343f; border-radius: 4px;
            color: {TEXT_PRIMARY}; font-family: "Segoe UI", sans-serif; font-size: 12px;
            padding: 3px 22px 3px 8px; min-height: 18px;
        }}
        QComboBox:hover {{ border-color: {BORDER_HOVER}; }}
        QComboBox:focus {{ border-color: {BORDER_FOCUS}; }}
        QComboBox:disabled {{ background: #16181c; color: {TEXT_DISABLED}; border-color: #232730; }}
        QComboBox::drop-down {{ border: none; width: 18px; }}
        QComboBox QAbstractItemView {{
            background: #1a1d22; border: 1px solid {BORDER_CONTROL}; color: {TEXT_PRIMARY};
            selection-background-color: {ACCENT}; selection-color: #f0f4f8; outline: 0;
        }}
        QSpinBox {{
            background: {BG_INPUT}; border: 1px solid {BORDER_INPUT}; border-radius: 4px;
            color: {TEXT_PRIMARY}; font-family: "Segoe UI", sans-serif; font-size: 11.5px;
            padding: 2px 5px; min-height: 18px;
            selection-background-color: {ACCENT}; selection-color: #f0f4f8;
        }}
        QSpinBox:hover {{ border-color: {BORDER_HOVER}; }}
        QSpinBox:focus {{ border-color: {BORDER_FOCUS}; }}
        QSpinBox:disabled {{ background: #16181c; color: {TEXT_DISABLED}; border-color: #232730; }}
        QSpinBox[class="inlineSpin"] {{
            background: transparent; border: none; border-radius: 4px;
            color: {TEXT_SECONDARY}; font-size: 11px; font-weight: 600; padding: 0px; min-height: 18px;
        }}
        QSpinBox[class="inlineSpin"]:hover {{
            background: {BG_INPUT}; border: 1px solid {BORDER_INPUT}; color: {TEXT_PRIMARY};
        }}
        QSpinBox[class="inlineSpin"]:focus {{
            background: {BG_INPUT}; border: 1px solid {BORDER_FOCUS}; color: #f0f4f8;
        }}
        QSpinBox[class="inlineSpin"]:disabled {{
            background: transparent; border: none; color: {TEXT_DISABLED};
        }}
        QSpinBox::up-button, QSpinBox::down-button {{
            subcontrol-origin: border; width: 0px; height: 0px; border: none;
        }}
        """
        + TOOLTIP_CSS
        + SCROLLBAR_CSS
    )


def set_dynamic_prop(widget: QWidget, prop: str, value: object) -> None:
    if widget.property(prop) == value:
        return
    widget.setProperty(prop, value)
    st = widget.style()
    if st is not None:
        st.unpolish(widget)
        st.polish(widget)


@contextmanager
def block_signals(widget: QObject) -> Iterator[None]:
    prev = widget.blockSignals(True)
    try:
        yield
    finally:
        widget.blockSignals(prev)


class FastTooltipStyle(QProxyStyle):
    def styleHint(self, hint, option=None, widget=None, returnData=None):
        if hint == QStyle.SH_ToolTip_WakeUpDelay:
            return 100
        return super().styleHint(hint, option, widget, returnData)


class _CustomCheckBase(QCheckBox):
    def __init__(self, text: str = "", parent: QWidget | None = None):
        super().__init__(text, parent)
        _sync_interactive_cursor(self)

    def changeEvent(self, event):
        if event.type() == QEvent.EnabledChange:
            _sync_interactive_cursor(self)
        super().changeEvent(event)

    def hitButton(self, pos) -> bool:
        return self.rect().contains(pos)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()


class DarkCheckBox(_CustomCheckBase):
    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self.font())
        tw = fm.horizontalAdvance(self.text()) if self.text() else 0
        w = 16 + (7 + tw if tw else 0) + 4
        h = max(20, fm.height() + 4)
        return QSize(w, h)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        enabled = self.isEnabled()
        checked = self.isChecked()
        hovered = self.underMouse() and enabled
        pressed = self.isDown() and enabled
        focused = self.hasFocus() and enabled

        box_sz = 14.0
        bx = 1.0
        by = (self.height() - box_sz) * 0.5
        box_rect = QRectF(bx, by, box_sz, box_sz)

        if not enabled:
            fill = QColor("#223244") if checked else QColor("#15181d")
            border = QColor("#354b62") if checked else QColor("#2a2f38")
        elif checked:
            fill = QColor(ACCENT_PRESSED) if pressed else (QColor("#3a699b") if hovered else QColor(ACCENT))
            border = QColor(BORDER_FOCUS) if focused else (QColor("#7ab2eb") if hovered else QColor("#5c95d0"))
        else:
            fill = QColor("#121519") if pressed else (QColor("#1b2027") if hovered else QColor(BG_INPUT))
            border = QColor(BORDER_FOCUS) if focused else (QColor("#6994c2") if hovered else QColor("#4a5363"))

        p.setBrush(fill)
        p.setPen(QPen(border, 1.5 if focused else 1.25))
        p.drawRoundedRect(box_rect, 3.0, 3.0)

        if checked:
            ck_col = QColor("#f4f7fb") if enabled else QColor("#8d99a8")
            p.setPen(QPen(ck_col, 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(
                QPolygonF(
                    [
                        QPointF(bx + 3.2, by + 7.2),
                        QPointF(bx + 6.0, by + 10.0),
                        QPointF(bx + 10.9, by + 4.1),
                    ]
                )
            )

        txt = self.text()
        if txt:
            p.setFont(self.font())
            p.setPen(QColor(TEXT_PRIMARY) if enabled else QColor(TEXT_DISABLED))
            p.drawText(
                QRectF(bx + box_sz + 7.0, 0.0, max(0.0, self.width() - (bx + box_sz + 8.0)), float(self.height())),
                Qt.AlignLeft | Qt.AlignVCenter,
                txt,
            )


class ToggleSwitch(_CustomCheckBase):
    def __init__(self, text: str = "", parent: QWidget | None = None, bold_label: bool = True):
        super().__init__(text, parent)
        self._bold_label = bold_label

    def _label_font(self) -> QFont:
        f = QFont(self.font())
        if self._bold_label:
            f.setWeight(QFont.DemiBold)
        return f

    def sizeHint(self) -> QSize:
        fm = QFontMetrics(self._label_font())
        tw = fm.horizontalAdvance(self.text()) if self.text() else 0
        w = 32 + (8 + tw if tw else 0) + 4
        h = max(20, fm.height() + 4)
        return QSize(w, h)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        enabled = self.isEnabled()
        checked = self.isChecked()
        hovered = self.underMouse() and enabled
        pressed = self.isDown() and enabled
        focused = self.hasFocus() and enabled

        tw, th = 30.0, 16.0
        tx = 1.0
        ty = (self.height() - th) * 0.5
        track = QRectF(tx, ty, tw, th)

        if not enabled:
            t_fill = QColor("#223244") if checked else QColor("#15181d")
            t_border = QColor("#354b62") if checked else QColor("#2a2f38")
            knob_col = QColor("#8d99a8") if checked else QColor("#4b525e")
        elif checked:
            t_fill = QColor(ACCENT_PRESSED) if pressed else (QColor("#3a699b") if hovered else QColor(ACCENT))
            t_border = QColor(BORDER_FOCUS) if focused else (QColor("#7ab2eb") if hovered else QColor("#5c95d0"))
            knob_col = QColor("#f4f7fb")
        else:
            t_fill = QColor("#121519") if pressed else (QColor("#1a1f26") if hovered else QColor(BG_INSET))
            t_border = QColor(BORDER_FOCUS) if focused else (QColor("#6994c2") if hovered else QColor("#454e5e"))
            knob_col = QColor("#b4becb") if hovered else QColor("#8b95a5")

        p.setBrush(t_fill)
        p.setPen(QPen(t_border, 1.5 if focused else 1.2))
        p.drawRoundedRect(track, th * 0.5, th * 0.5)

        knob_d = 11.2
        kx = (tx + tw - knob_d - 2.4) if checked else (tx + 2.4)
        ky = ty + (th - knob_d) * 0.5
        p.setPen(Qt.NoPen)
        p.setBrush(knob_col)
        p.drawEllipse(QRectF(kx, ky, knob_d, knob_d))

        txt = self.text()
        if txt:
            p.setFont(self._label_font())
            p.setPen(
                QColor(TEXT_STRONG)
                if (enabled and checked)
                else (QColor(TEXT_PRIMARY) if enabled else QColor(TEXT_DISABLED))
            )
            p.drawText(
                QRectF(tx + tw + 8.0, 0.0, max(0.0, self.width() - (tx + tw + 9.0)), float(self.height())),
                Qt.AlignLeft | Qt.AlignVCenter,
                txt,
            )


class ConfirmActionButton(QPushButton):
    def __init__(
        self,
        idle_text: str,
        armed_text: str,
        on_confirm: Callable[[], None],
        *,
        timeout_ms: int = 3000,
        done_text: str | None = None,
        done_ms: int = 1500,
        parent: QWidget | None = None,
    ):
        super().__init__(idle_text, parent)
        self._idle_text = idle_text
        self._armed_text = armed_text
        self._done_text = done_text
        self._on_confirm = on_confirm
        self._armed = False
        self._done_showing = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(timeout_ms)
        self._timer.timeout.connect(self.disarm)
        self._done_timer = QTimer(self)
        self._done_timer.setSingleShot(True)
        self._done_timer.setInterval(done_ms)
        self._done_timer.timeout.connect(self._clear_done)
        self.setProperty("armed", "false")
        self.clicked.connect(self._handle_click)
        _sync_interactive_cursor(self)

    def changeEvent(self, event):
        if event.type() == QEvent.EnabledChange:
            _sync_interactive_cursor(self)
        super().changeEvent(event)

    @property
    def armed(self) -> bool:
        return self._armed

    def _clear_done(self) -> None:
        self._done_timer.stop()
        if self._done_showing:
            self._done_showing = False
            if not self._armed:
                self.setText(self._idle_text)

    def set_labels(self, idle_text: str, armed_text: str, done_text: str | None = None) -> None:
        self._idle_text = idle_text
        self._armed_text = armed_text
        if done_text is not None:
            self._done_text = done_text
        if self._armed:
            self.setText(self._armed_text)
        elif self._done_showing and self._done_text:
            self.setText(self._done_text)
        else:
            self.setText(self._idle_text)

    def disarm(self) -> None:
        self._timer.stop()
        self._done_timer.stop()
        self._done_showing = False
        if self._armed:
            self._armed = False
            set_dynamic_prop(self, "armed", "false")
        self.setText(self._idle_text)

    def _handle_click(self) -> None:
        if not self._armed:
            self._done_timer.stop()
            self._done_showing = False
            self._armed = True
            set_dynamic_prop(self, "armed", "true")
            self.setText(self._armed_text)
            self._timer.start()
            return
        self.disarm()
        self._on_confirm()
        if self._done_text:
            self._done_showing = True
            self.setText(self._done_text)
            self._done_timer.start()


class _IgnoreUnfocusedWheelFilter(QObject):
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Wheel and isinstance(watched, QWidget) and not watched.hasFocus():
            event.ignore()
            return True
        return False


_unfocused_wheel_filter: _IgnoreUnfocusedWheelFilter | None = None


def _clear_unfocused_wheel_filter(*_args):
    global _unfocused_wheel_filter
    _unfocused_wheel_filter = None


def install_unfocused_wheel_guard(widget: QWidget):
    global _unfocused_wheel_filter
    if _unfocused_wheel_filter is None:
        _unfocused_wheel_filter = _IgnoreUnfocusedWheelFilter(QApplication.instance())
        _unfocused_wheel_filter.destroyed.connect(_clear_unfocused_wheel_filter)
    widget.setFocusPolicy(Qt.StrongFocus)
    widget.installEventFilter(_unfocused_wheel_filter)


def configure_slider_page_step(sld: QSlider):
    span = max(1, sld.maximum() - sld.minimum())
    sld.setPageStep(1 if span <= 25 else max(1, span // 10))


class StyledComboBox(QComboBox):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        install_unfocused_wheel_guard(self)
        _sync_interactive_cursor(self)

    def changeEvent(self, event):
        if event.type() == QEvent.EnabledChange:
            _sync_interactive_cursor(self)
        super().changeEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        enabled = self.isEnabled()
        hovered = self.underMouse() and enabled
        col = QColor("#dbe4f0") if hovered else (QColor("#9aa4b2") if enabled else QColor("#535b67"))
        cx = self.width() - 11.5
        cy = self.height() * 0.5 + 0.5
        p.setPen(QPen(col, 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(
            QPolygonF(
                [
                    QPointF(cx - 3.3, cy - 1.6),
                    QPointF(cx, cy + 1.8),
                    QPointF(cx + 3.3, cy - 1.6),
                ]
            )
        )


def make_settings_card(title: str | None = None) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setProperty("class", "card")
    cl = QVBoxLayout(card)
    cl.setContentsMargins(10, 8, 10, 8)
    cl.setSpacing(6)
    card.title_label = None  # type: ignore[attr-defined]
    if title is not None:
        tl = QLabel(title)
        tl.setProperty("class", "cardTitle")
        cl.addWidget(tl)
        card.title_label = tl  # type: ignore[attr-defined]
    return card, cl
