"""A live dot in a section's header, beside its on/off switch: what the
feature is doing right now, as a tiny lamp would show it (see
engine/activity.py for what each feature's colour means).

- off: an empty ring - the feature is switched off, or not used here.
- standby: a grey dot - on, but the show isn't running.
- live: its colour, faint while it rests (the colour it last showed), lit
  up with a glow as it acts. A feature that darkens (dark pulses, the dark
  sweep) goes black inside a ring of the colour it dips instead.
"""
from __future__ import annotations

from typing import Tuple

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

from .. import theme

_WIDTH, _HEIGHT = 24, 20  # room for the glow round the dot - no taller than the switch beside it
_GLOW = _HEIGHT / 2.0
_DIAMETER = 13.0
_REST = 0.3  # how much of its colour a resting live dot keeps


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    t = max(0.0, min(1.0, t))
    return QColor.fromRgbF(
        a.redF() + (b.redF() - a.redF()) * t,
        a.greenF() + (b.greenF() - a.greenF()) * t,
        a.blueF() + (b.blueF() - a.blueF()) * t,
    )


class ActivityDot(QWidget):
    OFF, STANDBY, LIVE = "off", "standby", "live"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.state = self.OFF
        self.rgb: Tuple[float, float, float] = (1.0, 1.0, 1.0)
        self.level = 0.0
        self.dark = False

    def sizeHint(self) -> QSize:
        return QSize(_WIDTH, _HEIGHT)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    def set_off(self) -> None:
        self._set(self.OFF, self.rgb, 0.0, False)

    def set_standby(self) -> None:
        self._set(self.STANDBY, self.rgb, 0.0, False)

    def set_live(self, rgb, level: float, dark: bool = False) -> None:
        rgb = tuple(round(max(0.0, min(1.0, c)), 3) for c in rgb[:3])
        self._set(self.LIVE, rgb, round(max(0.0, min(1.0, level)), 3), dark)

    def _set(self, state, rgb, level, dark) -> None:
        if (state, rgb, level, dark) != (self.state, self.rgb, self.level, self.dark):
            self.state, self.rgb, self.level, self.dark = state, rgb, level, dark
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        center = QRectF(self.rect()).center()
        rect = QRectF(0.0, 0.0, _DIAMETER, _DIAMETER)
        rect.moveCenter(center)
        if self.state == self.OFF:
            painter.setPen(QPen(QColor(theme.DIM), 1.3))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(rect.adjusted(0.65, 0.65, -0.65, -0.65))
            return
        if self.state == self.STANDBY:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(theme.DIM))
            painter.drawEllipse(rect)
            return
        color = QColor.fromRgbF(*self.rgb)
        rest = _mix(QColor(theme.BORDER), color, _REST)
        if self.dark:
            painter.setBrush(_mix(rest, QColor("#000000"), self.level))
            ring = QColor(color)
            ring.setAlphaF(0.35 + 0.65 * self.level)
            painter.setPen(QPen(ring, 1.6))
            painter.drawEllipse(rect.adjusted(0.8, 0.8, -0.8, -0.8))
            return
        if self.level > 0.02:
            glow = QRadialGradient(center, _GLOW)
            inner = QColor(color)
            inner.setAlphaF(0.55 * self.level)
            outer = QColor(color)
            outer.setAlphaF(0.0)
            glow.setColorAt(_DIAMETER / 2.0 / _GLOW, inner)
            glow.setColorAt(1.0, outer)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(glow))
            painter.drawEllipse(center, _GLOW, _GLOW)
        painter.setPen(Qt.NoPen)
        painter.setBrush(_mix(rest, color, self.level))
        painter.drawEllipse(rect)
        if self.level > 0.5:  # a bright core, as a lit bulb
            core = QColor(255, 255, 255)
            core.setAlphaF(0.5 * (self.level - 0.5))
            painter.setBrush(core)
            painter.drawEllipse(center, _DIAMETER / 5.0, _DIAMETER / 5.0)
