# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
from __future__ import annotations

import copy

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QMainWindow, QPushButton, QScrollArea, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget, QGridLayout,
)

from .. import __version__
from ..core.config import Config
from ..core.engine import Engine
from ..core.midi import VIRTUAL_OK
from ..core.modes import CURVES
from .widgets import PedalBars, WheelDial

SIM_PUSH_DEG_S = 360.0      # how hard the simulated motor moves the dial at full force


class MainWindow(QMainWindow):
    def __init__(self, cfg: Config, engine: Engine):
        super().__init__()
        self.cfg = cfg
        self.engine = engine
        self._held = False
        self._building = True
        self._learned_seen = 0
        self.setWindowTitle(f"Wheel Bridge {__version__}")
        self.resize(1120, 720)

        root = QWidget()
        lay = QHBoxLayout(root)
        lay.setContentsMargins(14, 14, 14, 10)
        lay.setSpacing(16)
        self.setCentralWidget(root)

        # ---------------------------------------------------- left: live view
        left = QVBoxLayout()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("status")
        left.addWidget(self.status)
        self.dial = WheelDial()
        self.dial.turned.connect(self._sim_turn)
        self.dial.grabbed.connect(lambda h: setattr(self, "_held", h))
        left.addWidget(self.dial, 5)
        self.pedals = PedalBars()
        self.pedals.moved.connect(self._sim_pedal)
        left.addWidget(self.pedals, 2)
        row = QHBoxLayout()
        self.btn_center = QPushButton("Recentre detune")
        self.btn_center.clicked.connect(engine.recenter)
        self.btn_zero = QPushButton("Value to 0")
        self.btn_zero.clicked.connect(lambda: engine.set_encoder_value(0.0))
        self.btn_clutch = QPushButton("Hold: clutch")
        self.btn_clutch.setToolTip("While held, turning doesn't change the value and the wheel springs to centre")
        self.btn_clutch.pressed.connect(lambda: setattr(self.engine, "ui_clutch", True))
        self.btn_clutch.released.connect(lambda: setattr(self.engine, "ui_clutch", False))
        row.addWidget(self.btn_zero)
        row.addWidget(self.btn_center)
        row.addWidget(self.btn_clutch)
        left.addLayout(row)
        self.hint = QLabel()
        self.hint.setObjectName("hint")
        self.hint.setWordWrap(True)
        left.addWidget(self.hint)
        lay.addLayout(left, 6)

        # --------------------------------------------------- right: settings
        tabs = QTabWidget()
        tabs.addTab(self._scroll(self._mode_page()), "Wheel")
        tabs.addTab(self._scroll(self._feel_page()), "Feel")
        tabs.addTab(self._scroll(self._pedal_page()), "Pedals")
        tabs.addTab(self._scroll(self._setup_page()), "Setup")
        lay.addWidget(tabs, 5)

        self._building = False
        self._sync_mode_widgets()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)

    # ============================================================ builders
    @staticmethod
    def _scroll(w: QWidget) -> QScrollArea:
        s = QScrollArea()
        s.setWidgetResizable(True)
        s.setFrameShape(QScrollArea.NoFrame)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        s.setWidget(w)
        return s

    def _dspin(self, obj, attr, lo, hi, step=1.0, dec=1, suffix="", tip=""):
        w = QDoubleSpinBox()
        w.setRange(lo, hi)
        w.setSingleStep(step)
        w.setDecimals(dec)
        w.setSuffix(suffix)
        w.setValue(getattr(obj(), attr))
        w.setToolTip(tip)
        w.valueChanged.connect(lambda v: self._set(obj, attr, float(v)))
        return w

    def _ispin(self, obj, attr, lo, hi, suffix="", tip="", special=None):
        w = QSpinBox()
        w.setRange(lo, hi)
        w.setSuffix(suffix)
        if special:
            w.setSpecialValueText(special)
        w.setValue(getattr(obj(), attr))
        w.setToolTip(tip)
        w.valueChanged.connect(lambda v: self._set(obj, attr, int(v)))
        return w

    def _check(self, obj, attr, text, tip=""):
        w = QCheckBox(text)
        w.setChecked(getattr(obj(), attr))
        w.setToolTip(tip)
        w.toggled.connect(lambda v: self._set(obj, attr, bool(v)))
        return w

    def _pct(self, obj, attr, tip=""):
        w = QSpinBox()
        w.setRange(0, 100)
        w.setSuffix(" %")
        w.setValue(round(getattr(obj(), attr) * 100))
        w.setToolTip(tip)
        w.valueChanged.connect(lambda v: self._set(obj, attr, v / 100.0))
        return w

    def _mode_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        self.mode_box = QComboBox()
        self.mode_box.addItems(["Endless encoder → CC", "Fine detune → pitch bend"])
        self.mode_box.setCurrentIndex(0 if self.cfg.mode == "encoder" else 1)
        self.mode_box.currentIndexChanged.connect(
            lambda i: self._set(lambda: self.cfg, "mode", "encoder" if i == 0 else "fine"))
        v.addWidget(QLabel("What the wheel does"))
        v.addWidget(self.mode_box)

        E = lambda: self.cfg.encoder
        self.enc_group = g = QGroupBox("Endless encoder")
        f = QFormLayout(g)
        f.addRow("MIDI channel", self._ispin(E, "channel", 1, 16))
        f.addRow("CC number", self._ispin(E, "cc", 0, 127, tip="0–31 can be 14-bit (LSB goes on CC+32)"))
        f.addRow("", self._check(E, "hires", "14-bit (CC + CC+32)"))
        f.addRow("Wheel travel for 0→max", self._dspin(E, "degrees_per_sweep", 10, 7200, 10, 0, "°"))
        f.addRow("Spin acceleration", self._dspin(E, "accel", 0, 4, 0.1, 2,
                 tip="0 = linear. Higher = fast spins cover more ground."))
        f.addRow("Soft clip starts at", self._pct(E, "knee", "Output value where the tanh shoulder begins"))
        f.addRow("Over-travel (clip zone)", self._pct(E, "headroom", "Extra wheel travel past full, squeezed by the soft clipper"))
        f.addRow("Spin-speed CC", self._ispin(E, "velocity_cc", -1, 127, special="Off",
                 tip="Sends how fast you're spinning as a 7-bit CC"))
        v.addWidget(g)

        F = lambda: self.cfg.fine
        self.fine_group = g = QGroupBox("Fine detune")
        f = QFormLayout(g)
        f.addRow("MIDI channel", self._ispin(F, "channel", 1, 16))
        f.addRow("Wheel travel per semitone", self._dspin(F, "degrees_per_semitone", 5, 3600, 5, 0, "°"))
        f.addRow("Synth bend range", self._dspin(F, "bend_range", 0.5, 48, 0.5, 1, " st",
                 tip="Must match the synth. With RPN on, the synth is told."))
        f.addRow("", self._check(F, "send_rpn", "Tell the synth the bend range (RPN 0)"))
        f.addRow("Detent every", self._dspin(F, "notch_cents", 0, 100, 5, 0, " ¢",
                 tip="Feel a click at this spacing. 0 = smooth."))
        b = QPushButton("Send bend range now")
        b.clicked.connect(self.engine.send_bend_range)
        f.addRow("", b)
        self.res_label = QLabel()
        self.res_label.setObjectName("hint")
        self.res_label.setWordWrap(True)
        f.addRow(self.res_label)
        v.addWidget(g)
        v.addStretch(1)
        return page

    def _feel_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        L = lambda: self.cfg.feel
        g = QGroupBox("Force feedback")
        f = QFormLayout(g)
        f.addRow("", self._check(L, "enabled", "Force feedback on"))
        cap = self._pct(L, "torque_cap", "Hard ceiling on every force this app sends")
        cap.setMaximum(60)
        f.addRow("Torque cap", cap)
        f.addRow("End-stop wall", self._pct(L, "wall"))
        f.addRow("Clip-zone resistance", self._pct(L, "clip_push"))
        f.addRow("Resistance curve", self._dspin(L, "clip_curve", 0.3, 5, 0.1, 1,
                 tip="Above 1: soft at the knee, steep at the end"))
        f.addRow("Grit (rumble in clip zone)", self._pct(L, "grit"))
        f.addRow("Grit frequency", self._dspin(L, "grit_hz", 5, 200, 5, 0, " Hz"))
        f.addRow("Damping (drag)", self._pct(L, "damping"))
        f.addRow("Friction", self._pct(L, "friction"))
        f.addRow("Detent strength", self._pct(L, "detent"))
        f.addRow("", self._check(L, "invert_force", "Reverse force direction",
                 tip="Tick if the probe pulse pulled the wrong way"))
        v.addWidget(g)
        note = QLabel("Constant forces are sent as 120 ms pulses and renewed 250 times a second. "
                      "If the app freezes or crashes, the base stops pushing on its own.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        return page

    def _pedal_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        learn = QPushButton("Learn pedal ranges (6 s: press each pedal fully)")
        learn.clicked.connect(lambda: self.engine.learn_pedals(6.0))
        v.addWidget(learn)
        for i in range(len(self.cfg.pedals)):
            P = (lambda i=i: self.cfg.pedals[i])
            g = QGroupBox(self.cfg.pedals[i].name)
            grid = QGridLayout(g)
            grid.addWidget(self._check(P, "enabled", "On"), 0, 0)
            grid.addWidget(QLabel("Axis"), 0, 1)
            grid.addWidget(self._ispin(P, "axis", 0, 15), 0, 2)
            grid.addWidget(QLabel("CC"), 0, 3)
            grid.addWidget(self._ispin(P, "cc", 0, 127), 0, 4)
            grid.addWidget(QLabel("Ch"), 1, 1)
            grid.addWidget(self._ispin(P, "channel", 1, 16), 1, 2)
            curve = QComboBox()
            curve.addItems(CURVES)
            curve.setCurrentText(self.cfg.pedals[i].curve)
            curve.currentTextChanged.connect(lambda t, P=P: self._set(P, "curve", t))
            grid.addWidget(QLabel("Curve"), 1, 3)
            grid.addWidget(curve, 1, 4)
            grid.addWidget(self._check(P, "hires", "14-bit"), 2, 0)
            grid.addWidget(self._check(P, "invert", "Invert"), 2, 1, 1, 2)
            v.addWidget(g)
        note = QLabel("Common choices: CC 11 expression, CC 2 breath, CC 4 foot, CC 1 mod wheel.")
        note.setObjectName("hint")
        note.setWordWrap(True)
        v.addWidget(note)
        v.addStretch(1)
        return page

    def _setup_page(self) -> QWidget:
        page = QWidget()
        v = QVBoxLayout(page)
        C = lambda: self.cfg
        g = QGroupBox("Wheel")
        f = QFormLayout(g)
        f.addRow("Rotation set on the base", self._dspin(C, "rotation_deg", 90, 2700, 10, 0, "°",
                 tip="Must match Pit House / Boxflat, or degrees will be off"))
        f.addRow("Wheel axis", self._ispin(C, "wheel_axis", 0, 15))
        f.addRow("", self._check(C, "invert_wheel", "Reverse wheel direction"))
        f.addRow("Clutch button", self._ispin(C, "clutch_button", -1, 63, special="None",
                 tip="Hold this wheel button to turn without changing the value (ratchet)"))
        f.addRow("Clutch spring-back", self._pct(C, "clutch_return",
                 "While clutched, how hard the wheel returns to centre"))
        v.addWidget(g)

        g = QGroupBox("MIDI output")
        f = QFormLayout(g)
        self.port_box = QComboBox()
        self._fill_ports()
        self.port_box.currentIndexChanged.connect(self._port_changed)
        ref = QPushButton("Refresh")
        ref.clicked.connect(self._fill_ports)
        row = QHBoxLayout()
        row.addWidget(self.port_box, 1)
        row.addWidget(ref)
        f.addRow("Send to", row)
        if not VIRTUAL_OK:
            n = QLabel("Windows can't make virtual MIDI ports by itself. Install loopMIDI, "
                       "make a port, then pick it here.")
            n.setObjectName("hint")
            n.setWordWrap(True)
            f.addRow(n)
        v.addWidget(g)
        self.info = QLabel()
        self.info.setObjectName("hint")
        self.info.setWordWrap(True)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        v.addWidget(self.info)
        v.addStretch(1)
        return page

    def _fill_ports(self) -> None:
        self.port_box.blockSignals(True)
        self.port_box.clear()
        self.port_box.addItem("Virtual port “Wheel Bridge”" if VIRTUAL_OK else "First available port", "")
        for p in self.engine.midi.list_ports():
            self.port_box.addItem(p, p)
        i = self.port_box.findData(self.cfg.midi_port)
        self.port_box.setCurrentIndex(max(0, i))
        self.port_box.blockSignals(False)

    def _port_changed(self, _):
        self._set(lambda: self.cfg, "midi_port", self.port_box.currentData() or "")

    # ============================================================ config
    def _set(self, obj, attr, value) -> None:
        if self._building:
            return
        setattr(obj(), attr, value)
        if attr == "mode":
            self._sync_mode_widgets()
        self.engine.apply_config(copy.deepcopy(self.cfg))
        self._save_soon()

    def _sync_mode_widgets(self) -> None:
        enc = self.cfg.mode == "encoder"
        self.enc_group.setVisible(enc)
        self.fine_group.setVisible(not enc)
        self.btn_zero.setVisible(enc)
        self.btn_center.setVisible(not enc)

    def _save_soon(self) -> None:
        if not hasattr(self, "_save_t"):
            self._save_t = QTimer(self)
            self._save_t.setSingleShot(True)
            self._save_t.timeout.connect(self._save)
        self._save_t.start(600)

    def _save(self) -> None:
        try:
            self.cfg.save()
        except OSError:
            pass

    # ============================================================ simulation
    def _sim_turn(self, d: float) -> None:
        w = self.engine.wheel
        if w is not None and getattr(w, "simulated", False):
            w.set_angle(w.angle() + d)

    def _sim_pedal(self, i: int, v: float) -> None:
        w = self.engine.wheel
        if w is not None and getattr(w, "simulated", False) and i < len(self.cfg.pedals):
            w.set_axis(self.cfg.pedals[i].axis, v)

    # ============================================================ refresh
    def _tick(self) -> None:
        s = self.engine.snapshot()
        if self.engine.learned != self._learned_seen:
            self._learned_seen = self.engine.learned
            for mine, theirs in zip(self.cfg.pedals, self.engine.cfg.pedals):
                mine.raw_min, mine.raw_max = theirs.raw_min, theirs.raw_max
            self._save_soon()
        w = self.engine.wheel
        sim = s.simulated
        self.dial.set_interactive(sim) if self.dial.interactive != sim else None
        self.pedals.interactive = sim

        # In simulation the "motor" nudges the dial when you let go.
        if sim and not self._held and abs(s.force) > 0.001 and w is not None:
            w.set_angle(w.angle() + s.force / max(self.cfg.feel.torque_cap, 0.01) * SIM_PUSH_DEG_S * 0.016)

        d = self.dial
        d.mode = s.mode
        d.angle = s.angle_deg
        d.force, d.cap = s.force, self.cfg.feel.torque_cap
        d.wall = s.wall
        if s.mode == "encoder":
            e = self.cfg.encoder
            d.pos, d.value = s.enc_pos, s.enc_out
            d.pos_max, d.knee = 1 + e.headroom, e.knee
            v14 = round(s.enc_out * 16383)
            d.big = f"{round(s.enc_out * 127)}"
            d.small = (f"CC {e.cc} · 14-bit {v14}" if e.hires and e.cc < 32 else f"CC {e.cc}") + \
                      (" · clipping" if s.clip_depth > 0 else "")
        else:
            fs = self.cfg.fine
            d.cents, d.range_cents = s.cents, fs.bend_range * 100
            d.big = f"{s.cents:+.1f}¢"
            d.small = f"pitch bend {s.bend14}"
        if s.clutch:
            d.small += " · CLUTCH"
        d.update()

        self.pedals.items = [(n, v, en, f"CC {p.cc}" if en else "off")
                             for (n, v, _r, en), p in zip(s.pedals, self.cfg.pedals)]
        self.pedals.update()

        ffb = ("force feedback on" if s.has_ffb else "no force feedback") if not sim else "simulated"
        self.status.setText(f"<b>{s.device}</b> · {ffb}<br>MIDI → {s.midi}"
                            + (f"<br><span style='color:#ff8a5c'>{s.error}</span>" if s.error else ""))
        if sim:
            self.hint.setText("Simulation: drag the wheel to turn it, scroll for fine moves (Shift = finer), "
                              "drag the pedal bars. Let go in the clip zone to feel the motor push back.")
        elif self.engine.learning:
            self.hint.setText("Learning pedal ranges… press each pedal all the way down.")
        else:
            self.hint.setText("")

        rot = self.cfg.rotation_deg
        per_turn = 65536 * 360 / rot
        self.res_label.setText(
            f"At {rot:.0f}° rotation the wheel gives ~{per_turn:,.0f} steps per turn; "
            f"pitch bend has {16384 / (2 * self.cfg.fine.bend_range):,.0f} per semitone.")
        self.info.setText(
            f"Engine {s.tick_hz:.0f} Hz · axes {len(s.raw_axes)}: "
            + " ".join(f"A{i}={a}" for i, a in enumerate(s.raw_axes))
            + (f"<br>Buttons held: {', '.join(str(i) for i, b in enumerate(s.buttons) if b) or 'none'}" if s.buttons else "")
            + (f"<br>Effects: {', '.join(s.ffb_effects)}" if s.ffb_effects else "")
            + f"<br>Settings file: {self.cfg.path()}")

    def closeEvent(self, e):
        self._save()
        self.engine.stop()
        self.engine.join(timeout=1.5)
        super().closeEvent(e)
