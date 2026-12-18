# SPDX-License-Identifier: GPL-3.0-or-later
import math
import time

import pytest

from wheelbridge.core import feel
from wheelbridge.core.config import Config
from wheelbridge.core.engine import Engine
from wheelbridge.core.midi import MidiOut
from wheelbridge.core.modes import (EncoderMode, EncoderSettings, FineMode, FineSettings,
                                    PedalSettings, pedal_value, soft_clip)


# ------------------------------------------------------------------ soft clip
def test_soft_clip_identity_below_knee_and_lands_on_one():
    assert soft_clip(0.5, 0.8, 1.25) == 0.5
    assert soft_clip(1.25, 0.8, 1.25) == pytest.approx(1.0)
    xs = [0.8 + i * 0.01 for i in range(46)]
    ys = [soft_clip(x, 0.8, 1.25) for x in xs]
    assert all(b >= a for a, b in zip(ys, ys[1:]))          # monotonic
    assert ys[-1] <= 1.0


# ------------------------------------------------------------------ encoder
def test_encoder_linear_without_accel():
    m = EncoderMode(EncoderSettings(degrees_per_sweep=720, accel=0, knee=1.0, headroom=0))
    for _ in range(360):
        m.feed(1.0, 0.002)
    assert m.output == pytest.approx(0.5, abs=1e-9)


def test_encoder_wall_and_unwind():
    s = EncoderSettings(degrees_per_sweep=100, accel=0, headroom=0.0, knee=1.0, stop_slack_deg=40)
    m = EncoderMode(s)
    m.feed(130, 0.1)                       # 100 to the top, 30 into the wall
    assert m.pos == 1.0
    assert m.overshoot == pytest.approx(30)
    assert m.wall == pytest.approx(0.75)
    m.feed(-20, 0.1)                       # unwinds slack first, value unchanged
    assert m.pos == 1.0 and m.overshoot == pytest.approx(10)
    m.feed(-20, 0.1)                       # 10 slack, then 10 deg of real travel
    assert m.overshoot == 0 and m.pos == pytest.approx(0.9)


def test_encoder_bottom_wall_is_negative():
    m = EncoderMode(EncoderSettings(degrees_per_sweep=100, accel=0))
    m.feed(-30, 0.1)
    assert m.pos == 0 and m.wall < 0


def test_encoder_clip_depth():
    s = EncoderSettings(degrees_per_sweep=100, accel=0, knee=0.8, headroom=0.2)
    m = EncoderMode(s)
    m.feed(90, 0.1)
    assert m.clip_depth == pytest.approx(0.25)
    assert 0.8 < m.output < 0.9


# ------------------------------------------------------------------ fine
def test_one_turn_is_one_semitone():
    m = FineMode(FineSettings(degrees_per_semitone=360, bend_range=2))
    m.feed(360, 0.1)
    assert m.cents == pytest.approx(100)
    assert m.bend14 == 8192 + round(0.5 * 8191)


def test_fine_limits_and_recenter():
    m = FineMode(FineSettings(degrees_per_semitone=360, bend_range=1))
    m.feed(400, 0.1)
    assert m.bend14 == 16383 and m.overshoot == pytest.approx(40)
    m.recenter()
    assert m.bend14 == 8192


def test_detent_phase():
    m = FineMode(FineSettings(notch_cents=100))
    m.feed(360 * 0.25, 0.1)
    assert m.notch_phase == pytest.approx(0.25)


# ------------------------------------------------------------------ pedals
def test_pedal_curve_and_deadzone():
    p = PedalSettings(deadzone=0.0)
    assert pedal_value(-32768, p) == 0
    assert pedal_value(32767, p) == 1
    p.curve = "hard"
    assert pedal_value(0, p) == pytest.approx(0.25, abs=1e-3)
    p.invert = True
    p.curve = "linear"
    assert pedal_value(32767, p) == 0


# ------------------------------------------------------------------ feel
def test_feel_never_exceeds_cap():
    fs = feel.FeelSettings(torque_cap=0.3, wall=1, clip_push=1, grit=1, detent=1)
    m = EncoderMode(EncoderSettings(degrees_per_sweep=10, accel=0))
    m.feed(10_000, 0.01)
    t = feel.compute(fs, m, 1000)
    assert abs(t.force) <= 0.3 + 1e-9 and t.grit <= 0.3 + 1e-9
    assert t.force < 0                       # pushes back down


def test_feel_detent_pulls_to_notch():
    fs = feel.FeelSettings(torque_cap=1.0, detent=1.0)
    m = FineMode(FineSettings(notch_cents=100))
    m.feed(360 * 0.1, 0.1)                   # 10 cents past a notch
    assert feel.compute(fs, m, 0).force < 0
    m.feed(-360 * 0.2, 0.1)                  # 10 cents below
    assert feel.compute(fs, m, 0).force > 0


def test_feel_invert_and_disable():
    m = EncoderMode(EncoderSettings(degrees_per_sweep=10))
    m.feed(100, 0.1)
    on = feel.compute(feel.FeelSettings(), m, 0).force
    inv = feel.compute(feel.FeelSettings(invert_force=True), m, 0).force
    assert inv == -on
    assert feel.compute(feel.FeelSettings(enabled=False), m, 0).force == 0


# ------------------------------------------------------------------ midi
class Rec:
    def __init__(self):
        self.msgs = []

    def send_message(self, m):
        self.msgs.append(list(m))

    def close_port(self):
        pass


def make_midi():
    m = MidiOut()
    m._out = Rec()
    return m


def test_cc14_pair_and_dedupe():
    m = make_midi()
    m.cc14(1, 1, 1.0)
    assert m._out.msgs == [[0xB0, 1, 127], [0xB0, 33, 127]]
    m.cc14(1, 1, 1.0)
    assert len(m._out.msgs) == 2             # unchanged -> nothing
    m.cc14(1, 1, 1.0 - 1 / 16383)            # only LSB moves
    assert m._out.msgs[-1] == [0xB0, 33, 126] and len(m._out.msgs) == 3


def test_cc_above_31_falls_back_to_7bit():
    m = make_midi()
    m.cc14(2, 74, 0.5)
    assert m._out.msgs == [[0xB1, 74, 64]]


def test_pitch_bend_bytes():
    m = make_midi()
    m.pitch_bend(1, 8192)
    assert m._out.msgs == [[0xE0, 0, 64]]


def test_rpn_bend_range():
    m = make_midi()
    m.bend_range(1, 2)
    assert m._out.msgs[:4] == [[0xB0, 101, 0], [0xB0, 100, 0], [0xB0, 6, 2], [0xB0, 38, 0]]
    assert m._out.msgs[-2:] == [[0xB0, 101, 127], [0xB0, 100, 127]]


# ------------------------------------------------------------------ config
def test_config_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    c = Config()
    c.mode = "fine"
    c.fine.degrees_per_semitone = 180
    c.pedals[0].cc = 7
    c.feel.torque_cap = 0.2
    c.save()
    d = Config.load()
    assert d.mode == "fine" and d.fine.degrees_per_semitone == 180
    assert d.pedals[0].cc == 7 and d.feel.torque_cap == 0.2


def test_config_ignores_junk():
    c = Config.from_dict({"mode": "fine", "nonsense": 1, "encoder": {"cc": 3, "bogus": 2}})
    assert c.mode == "fine" and c.encoder.cc == 3


# ------------------------------------------------------------------ engine
def run_engine(cfg, fn, secs=0.4):
    e = Engine(cfg, simulate=True)
    e.midi.open = lambda port=None: "test"
    e.midi._out = e.rec = Rec()
    e.start()
    t0 = time.monotonic()
    while e.wheel is None and time.monotonic() - t0 < 2:
        time.sleep(0.01)
    fn(e)
    time.sleep(secs)
    snap = e.snapshot()
    e.stop()
    e.join(2)
    return e, snap


def test_engine_encoder_and_pedals_send_midi():
    cfg = Config()
    cfg.encoder.accel = 0
    cfg.encoder.degrees_per_sweep = 360

    def go(e):
        time.sleep(0.05)
        e.wheel.set_angle(180)
        e.wheel.set_axis(1, 1.0)

    e, s = run_engine(cfg, go)
    assert s.enc_out == pytest.approx(0.5, abs=0.01)
    msgs = e.rec.msgs
    assert [0xB0, 74, 64] in msgs                     # CC74 7-bit (74 > 31)
    assert [0xB0, 11, 127] in msgs                    # throttle CC11 MSB


def test_engine_clutch_freezes_value_and_springs_home():
    cfg = Config()
    cfg.encoder.accel = 0

    def go(e):
        time.sleep(0.05)
        e.ui_clutch = True
        e.wheel.set_angle(200)

    e, s = run_engine(cfg, go)
    assert s.clutch and s.enc_pos == 0
    assert s.force < 0                                 # pulling back toward centre


def test_engine_fine_mode_sends_rpn_on_switch():
    cfg = Config()

    def go(e):
        c = Config.from_dict(cfg.to_dict())
        c.mode = "fine"
        e.apply_config(c)
        time.sleep(0.05)
        e.wheel.set_angle(90)

    e, s = run_engine(cfg, go)
    assert s.cents == pytest.approx(25, abs=0.5)
    assert [0xB0, 101, 0] in e.rec.msgs
    assert any(m[0] == 0xE0 for m in e.rec.msgs)
