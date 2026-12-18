# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""Custom-drawn widgets: the wheel dial and the pedal bars."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

ACCENT = QColor("#3d6bff")
CLIP = QColor("#ffb020")
HOT = QColor("#ff4d3d")
TRACK = QColor(255, 255, 255, 28)
INK = QColor("#e8ecf8")
MUTE = QColor("#8f98b5")


class WheelDial(QWidget):
    """Shows the wheel turning, the value arc and the force. In simulation it
    is also the wheel: drag to turn, scroll for fine moves."""

    turned = Signal(float)      # delta degrees from the user
    grabbed = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 320)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.interactive = False
        self.mode = "encoder"
        self.angle = 0.0
        self.value = 0.0        # encoder output 0..1
        self.pos = 0.0          # encoder internal position (may exceed 1)
        self.pos_max = 1.25
        self.knee = 0.8
        self.wall = 0.0
        self.cents = 0.0
        self.range_cents = 200.0
        self.force = 0.0
        self.cap = 0.3
        self.big = "0"
        self.small = ""
        self._drag = None
        self.setCursor(Qt.ArrowCursor)

    def set_interactive(self, on: bool) -> None:
        self.interactive = on
        self.setCursor(Qt.OpenHandCursor if on else Qt.ArrowCursor)

    # ---------------------------------------------------------------- input
    def _ang(self, p) -> float:
        c = self.rect().center()
        return math.degrees(math.atan2(p.y() - c.y(), p.x() - c.x()))

    def mousePressEvent(self, e):
        if self.interactive and e.button() == Qt.LeftButton:
            self._drag = self._ang(e.position())
            self.setCursor(Qt.ClosedHandCursor)
            self.grabbed.emit(True)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            a = self._ang(e.position())
            d = a - self._drag
            d = (d + 180) % 360 - 180
            self._drag = a
            if d:
                self.turned.emit(d)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.setCursor(Qt.OpenHandCursor)
            self.grabbed.emit(False)

    def wheelEvent(self, e):
        if self.interactive:
            step = 0.2 if e.modifiers() & Qt.ShiftModifier else 2.0
            n = e.angleDelta().y() / 120 or e.angleDelta().x() / 120
            self.turned.emit(n * step)

    # ---------------------------------------------------------------- paint
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height()) - 16
        c = QPointF(self.width() / 2, self.height() / 2)
        r = side / 2
        ring = QRectF(c.x() - r + 10, c.y() - r + 10, 2 * r - 20, 2 * r - 20)

        # value arc track
        pen = QPen(TRACK, 14, Qt.SolidLine, Qt.FlatCap)
        p.setPen(pen)
        if self.mode == "encoder":
            start, span = 225.0, -270.0
            p.drawArc(ring, int(start * 16), int(span * 16))
            # clip zone marker (outer travel past the knee)
            kf = self.knee / self.pos_max
            p.setPen(QPen(QColor(CLIP.red(), CLIP.green(), CLIP.blue(), 60), 14, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(ring, int((start + span * kf) * 16), int(span * (1 - kf) * 16))
            # position (internal) then value
            frac = max(0.0, min(1.0, self.pos / self.pos_max))
            p.setPen(QPen(ACCENT, 14, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(ring, int(start * 16), int(span * min(frac, kf) * 16))
            if frac > kf:
                p.setPen(QPen(CLIP, 14, Qt.SolidLine, Qt.FlatCap))
                p.drawArc(ring, int((start + span * kf) * 16), int(span * (frac - kf) * 16))
        else:
            start, span = 225.0, -270.0
            p.drawArc(ring, int(start * 16), int(span * 16))
            frac = max(-1.0, min(1.0, self.cents / max(self.range_cents, 1)))
            p.setPen(QPen(ACCENT, 14, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(ring, int(90 * 16), int(-135 * frac * 16))
            # semitone ticks
            p.setPen(QPen(MUTE, 2))
            semis = int(self.range_cents // 100)
            for k in range(-semis, semis + 1):
                a = math.radians(90 - 135 * k * 100 / self.range_cents)
                o = r - 2
                i = r - 26
                p.drawLine(QPointF(c.x() + o * math.cos(a), c.y() - o * math.sin(a)),
                           QPointF(c.x() + i * math.cos(a), c.y() - i * math.sin(a)))

        # end-stop glow
        if abs(self.wall) > 0.01:
            g = QColor(HOT)
            g.setAlpha(int(60 + 160 * min(1, abs(self.wall))))
            p.setPen(QPen(g, 6))
            p.drawEllipse(ring.adjusted(-12, -12, 12, 12))

        # the wheel itself
        wr = r * 0.66
        p.save()
        p.translate(c)
        p.rotate(self.angle)
        p.setPen(QPen(QColor("#2a3354"), wr * 0.16))
        p.drawEllipse(QPointF(0, 0), wr, wr)
        p.setPen(QPen(QColor("#3a4670"), wr * 0.1, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(-wr, wr * 0.08), QPointF(-wr * 0.3, wr * 0.08))
        p.drawLine(QPointF(wr, wr * 0.08), QPointF(wr * 0.3, wr * 0.08))
        p.drawLine(QPointF(0, wr * 0.35), QPointF(0, wr))
        p.setBrush(QColor("#1b2240"))
        p.setPen(QPen(QColor("#3a4670"), 3))
        p.drawEllipse(QPointF(0, wr * 0.08), wr * 0.34, wr * 0.34)
        p.setPen(Qt.NoPen)
        p.setBrush(CLIP)
        p.drawRoundedRect(QRectF(-wr * 0.06, -wr * 1.08, wr * 0.12, wr * 0.22), 3, 3)
        p.restore()

        # readout
        p.setPen(INK)
        f = QFont(self.font())
        f.setPointSizeF(max(14.0, side / 13))
        f.setBold(True)
        p.setFont(f)
        p.drawText(QRectF(c.x() - r, c.y() - side * 0.06, 2 * r, side * 0.12), Qt.AlignCenter, self.big)
        f.setPointSizeF(max(9.0, side / 34))
        f.setBold(False)
        p.setFont(f)
        p.setPen(MUTE)
        p.drawText(QRectF(c.x() - r, c.y() + side * 0.06, 2 * r, side * 0.06), Qt.AlignCenter, self.small)

        # force arrow under the hub
        if abs(self.force) > 0.002 and self.cap > 0:
            k = max(-1.0, min(1.0, self.force / self.cap))
            y = c.y() + r * 0.86
            p.setPen(QPen(HOT if abs(k) > 0.6 else CLIP, 5, Qt.SolidLine, Qt.RoundCap))
            x2 = c.x() + k * r * 0.45
            p.drawLine(QPointF(c.x(), y), QPointF(x2, y))
            s = 8 if k > 0 else -8
            path = QPainterPath(QPointF(x2 + s, y))
            path.lineTo(x2, y - 7)
            path.lineTo(x2, y + 7)
            path.closeSubpath()
            p.fillPath(path, p.pen().color())
        p.end()


class PedalBars(QWidget):
    """One vertical bar per pedal. Draggable in simulation."""

    moved = Signal(int, float)      # pedal index, value 0..1

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(220, 170)
        self.items: list[tuple[str, float, bool, str]] = []   # name, value, enabled, label
        self.interactive = False
        self._drag = -1

    def _geo(self):
        n = max(1, len(self.items))
        w = self.width() / n
        top, bot = 8, self.height() - 40
        return n, w, top, bot

    def _hit(self, pos):
        n, w, top, bot = self._geo()
        i = int(pos.x() // w)
        v = 1 - (pos.y() - top) / max(1, bot - top)
        return min(n - 1, max(0, i)), max(0.0, min(1.0, v))

    def mousePressEvent(self, e):
        if self.interactive and self.items:
            i, v = self._hit(e.position())
            self._drag = i
            self.moved.emit(i, v)

    def mouseMoveEvent(self, e):
        if self._drag >= 0:
            _, v = self._hit(e.position())
            self.moved.emit(self._drag, v)

    def mouseReleaseEvent(self, e):
        if self._drag >= 0:
            self.moved.emit(self._drag, 0.0)   # pedals spring back
            self._drag = -1

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        n, w, top, bot = self._geo()
        for i, (name, v, en, label) in enumerate(self.items):
            x = i * w + w * 0.28
            bw = w * 0.44
            p.setPen(Qt.NoPen)
            p.setBrush(TRACK)
            p.drawRoundedRect(QRectF(x, top, bw, bot - top), 6, 6)
            h = (bot - top) * v
            p.setBrush(ACCENT if en else MUTE)
            p.drawRoundedRect(QRectF(x, bot - h, bw, h), 6, 6)
            p.setPen(INK if en else MUTE)
            p.drawText(QRectF(i * w, bot + 4, w, 18), Qt.AlignCenter, name)
            p.setPen(MUTE)
            p.drawText(QRectF(i * w, bot + 20, w, 18), Qt.AlignCenter, label)
        p.end()
